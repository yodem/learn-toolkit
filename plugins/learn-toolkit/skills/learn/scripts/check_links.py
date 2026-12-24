#!/usr/bin/env python3
"""Check a /learn summary: its sections, the source of each claim, its links and five claims.

  check_links.py structure SUMMARY.md     sections and sources only, no network
  check_links.py run FOLDER               all of it; writes FOLDER/checks.json, prints the claims to compare
  check_links.py verdicts FOLDER          record FOLDER/verdicts.json: [{"n":1,"verdict":"supported","quote":"..."}]

A link is `ok` (it answered), `broken` (gone or no such host), `no answer` (time-out or
server error) or `not checked` (it refuses robots, or is no public web address). `not
checked` is not an error and never counts as verified. A citation of a Trove book must match
a digest. A claim that was `not found` stays bound to its place in the text: whatever stands
there next is compared first. Exit 1 when something needs repair.
"""
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import sys
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

SECTIONS = ["Basics", "Advanced usage", "Related research"]
VERDICTS = ("supported", "not found", "not checked")
CLAIMS = 5
TIMEOUT = 15
MAX_REDIRECTS = 5
REFUSES_ROBOTS = {401, 402, 403, 405, 406, 429, 451, 503, 999}
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; link-check)", "Accept": "*/*"}

LINK_RE = re.compile(r"\]\(\s*<?(https?://(?:[^\s()<>]|\([^\s()<>]*\))+)>?[^)]*\)")
BARE_RE = re.compile(r"(?<!\w)(https?://[^\s<>\"'`|]+)")
LIBRARY_RE = re.compile(r"\((?:Trove|Library)\s*[·:]\s*((?:[^()]|\([^()]*\))+)\)")
PAGES = r",\s*(?:pages?|pp?|עמ['׳]?)\.?\s*(\d[\d\s,–-]*)"
PAGE_RE = re.compile(PAGES + "$")
# "A, p. 1; Trove · B, p. 2": a `;` parts two sources after a page or before the word Trove;
# any other `;` belongs to a title
NEXT_RE = re.compile(rf"(?P<page>{PAGES});\s*(?:(?:Trove|Library)\s*[·:]\s*)?|\s*;\s*(?:Trove|Library)\s*[·:]\s*")
# a bracket that means a library source but is not written as LIBRARY_RE wants it; `[Library docs](https://...)` is a link
STRAY_RE = re.compile(r"[(\[]\s*(?:(?i:trove)|Library|library(?=\s*[·:]))\b(?:[^()\[\]]|\([^()]*\))*[)\]](?!\(\s*<?https?://)"
                      r"|;\s*(?:Trove|Library)\s*[·:][^()\[\]]*")
ALIKE = 0.6


# --- the text -------------------------------------------------------------

def without_code(text):
    text = re.sub(r"^(```|~~~).*?^\1[^\n]*$", "", text, flags=re.M | re.S)
    return re.sub(r"`[^`\n]*`", lambda m: "" if "://" in m.group() else m.group(), text)


def links_in(text):
    """Every web address in text, in order, once."""
    text = without_code(text)
    found = [(m.start(1), m.group(1)) for m in LINK_RE.finditer(text)]
    rest = LINK_RE.sub(lambda m: " " * len(m.group()), text)
    for m in BARE_RE.finditer(rest):
        url = m.group(1).rstrip(".,;:!?*_]")
        while url.endswith(")") and url.count(")") > url.count("("):
            url = url[:-1].rstrip(".,;:!?*_]")
        found.append((m.start(1), url))
    return list(dict.fromkeys(url for _, url in sorted(found)))


def same_url(url):
    """One spelling for addresses that name the same page."""
    parts = urlsplit(str(url).strip())
    if not parts.netloc:
        return str(url).strip()
    host = parts.netloc.lower().removeprefix("www.")
    return host + parts.path.rstrip("/") + (f"?{parts.query}" if parts.query else "")


def pages_in(text):
    """The pages that "12", "3-5" or "4, 9" names."""
    pages = set()
    for first, last in re.findall(r"(\d+)(?:\s*[-–]\s*(\d+))?", text):
        pages.update(range(int(first), min(int(last or first), int(first) + 1000) + 1))
    return pages


def book_and_pages(text):
    text = " ".join(re.sub(r"[*_]", "", text).split())
    page = PAGE_RE.search(text)
    return (text[:page.start()] if page else text).casefold(), pages_in(page.group(1)) if page else set()


def citations_in(text):
    """Every citation of a Trove book in text, in order, once."""
    found = []
    for m in LIBRARY_RE.finditer(without_code(text)):
        parts = NEXT_RE.sub(lambda n: (n.group("page") or "") + "\0", " ".join(m.group(1).split())).split("\0")
        # a web link in the same bracket is counted by links_in
        found += [part.strip() for part in parts if part.strip() and not re.match(r"\s*(?:\[|<?https?://)", part)]
    return list(dict.fromkeys(found))


def stray_citations(text):
    """Brackets that begin with Trove or Library in a form that no digest can be matched with."""
    rest = re.sub(r"`[^`\n]*`", "", LIBRARY_RE.sub("", without_code(text)))
    return [" ".join(m.group().split()) for m in STRAY_RE.finditer(rest)]


def library_source(citation, digests):
    """(address, problem) of a Trove citation; the address is None when no digest holds it."""
    book, pages = book_and_pages(citation)
    held = {}
    for digest in digests:
        address = re.fullmatch(r"trove:([^:\s]+)(?::(.*))?", str(digest.get("url", "")).strip())
        if address and book_and_pages(str(digest.get("title", "")))[0] == book:
            held.setdefault(address.group(1), set()).update(pages_in(address.group(2) or ""))
    if not held:
        return None, f"this book is in no digest, so no helper read it: {citation}"
    if not pages:
        return None, f"this citation names no page: {citation}"
    for book_id, read in held.items():
        if pages <= read:
            return f"trove:{book_id}:{','.join(map(str, sorted(pages)))}", None
    return None, f"this page is in no digest, so no helper read it: {citation}"


def sources_in(text, digests=()):
    """The addresses that text rests on; a Trove citation that no digest holds stays as it is written."""
    return links_in(text) + [library_source(c, digests)[0] or c for c in citations_in(text)]


def read_digests(folder):
    path = Path(folder) / "digests.json"
    if not path.is_file():
        return []
    digests = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(digests, list):
        raise ValueError("digests.json is not a list")
    return digests


def sections(text):
    """[(heading, body)] of the level-two sections, code left out."""
    parts = re.split(r"^##[ \t]+(.+?)[ \t]*$", without_code(text), flags=re.M)
    return list(zip(parts[1::2], parts[2::2]))


def blocks(body):
    """Paragraphs, list items and table rows that state something, open questions left out."""
    out, open_questions = [], False
    for chunk in re.split(r"\n\s*\n|\n(?=\s*(?:[-*+]|\d+\.)\s|\s*\||#)", body):
        chunk = " ".join(chunk.split())
        if not chunk or re.fullmatch(r"[|\s:*_-]+", chunk):
            continue
        if chunk.startswith("#"):
            open_questions = False
        if re.match(r"[#*_\s-]*(?:open questions?|שאלות פתוחות)", chunk, re.I):
            open_questions = True
        if chunk.startswith("#") or open_questions or re.sub(r"[*_\s]+$", "", chunk).endswith(":"):
            continue
        out.append(chunk)
    return out


def has_source(block):
    return bool(sources_in(block))


def structure_problems(text, digests=()):
    problems, found = [], sections(text)
    names = [name for name, _ in found]
    places = [next((i for i, n in enumerate(names) if n.lower().startswith(s.lower())), None) for s in SECTIONS]
    for section, place in zip(SECTIONS, places):
        if place is None:
            problems.append(f"the section `## {section}` is missing")
        elif not re.search(r"\w", re.sub(r"^#.*$", "", found[place][1], flags=re.M)):
            problems.append(f"the section `## {section}` is empty")
    known = [place for place in places if place is not None]
    if known != sorted(known):
        problems.append("the sections must stand in the order Basics, Advanced usage, Related research")
    if problems:
        return problems
    # everything after Basics rests on sources; Basics needs at least one
    if not has_source(" ".join(body for _, body in found[places[0]:places[1]])):
        problems.append("`## Basics` names no source")
    for name, body in found[places[1]:]:
        rows = []
        for block in blocks(body):
            if block.startswith("|"):
                rows.append(block)
            elif not has_source(block):
                problems.append(f"no source link in `## {name}`: {block[:90]}")
        if rows and not any(has_source(row) for row in rows):
            problems.append(f"no source link in a table of `## {name}`")
    problems += [f"write a library source as `(Trove · Book Title, p. N)`, not as: {stray}"
                 for stray in stray_citations(text)]
    if digests:
        digests = [d for d in digests if isinstance(d, dict)]
        sources = {same_url(d.get("url", "")) for d in digests}
        problems += [f"this link is in no digest, so no helper read it: {url}"
                     for url in links_in(text) if same_url(url) not in sources]
        problems += [problem for _, problem in (library_source(c, digests) for c in citations_in(text)) if problem]
    return problems


# --- the links ------------------------------------------------------------

class Unsafe(Exception):
    pass


def public_address(host, port, allow_private=False):
    """An address of host, refused when any of them lies outside the public internet."""
    addresses = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    if not allow_private:
        for address in addresses:
            ip = ipaddress.ip_address(address.split("%")[0])
            ip = getattr(ip, "ipv4_mapped", None) or ip
            if not ip.is_global or ip.is_multicast:
                raise Unsafe("not a public address")
    return addresses[0]


def request(method, url, allow_private):
    """One request to the address that was checked, so a second lookup cannot change it."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Unsafe("not a web address")
    if parts.username or parts.password:
        raise Unsafe("the address holds a login")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if not allow_private and port not in (80, 443, 8080, 8443):
        raise Unsafe("not a web port")
    host = parts.hostname.encode("idna").decode()
    sock = socket.create_connection((public_address(host, port, allow_private), port), TIMEOUT)
    try:
        if parts.scheme == "https":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        connection = http.client.HTTPConnection(host, port, timeout=TIMEOUT)
        connection.sock = sock
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
        query = f"?{quote(parts.query, safe='/%:@!$&()*+,;=~-._?')}" if parts.query else ""
        connection.request(method, path + query, headers=HEADERS)
        response = connection.getresponse()
        return response.status, response.getheader("Location")
    finally:
        sock.close()


def follow(method, url, allow_private):
    for _ in range(MAX_REDIRECTS + 1):
        status, location = request(method, url, allow_private)
        if status not in (301, 302, 303, 307, 308) or not location:
            return status
        url = urljoin(url, location)
    raise OSError("too many redirects")


def check_link(url, allow_private=False):
    """{"url", "status", "reason"} for one address. Nothing of the page is read or kept."""
    result = ("no answer", "")
    for method in ("HEAD", "GET"):  # some servers answer only GET
        try:
            code = follow(method, url, allow_private)
        except Unsafe as error:
            result = ("not checked", str(error))
            break
        except socket.gaierror as error:
            result = (("no answer", "name lookup failed for now") if error.errno == socket.EAI_AGAIN
                      else ("broken", "no such host"))
            continue
        except (OSError, http.client.HTTPException, ValueError) as error:
            result = ("no answer", type(error).__name__)
            continue
        if 200 <= code < 400:
            result = ("ok", str(code))
            break
        if code in REFUSES_ROBOTS:
            result = ("not checked", f"{code}, refuses robots")
        elif code >= 500:
            result = ("no answer", str(code))
        else:
            result = ("broken", str(code))
    return {"url": url, "status": result[0], "reason": result[1]}


def check_all(urls, allow_private=False):
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(lambda url: check_link(url, allow_private), urls))


# --- the claims -----------------------------------------------------------

def plain(sentence):
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", sentence)
    text = re.sub(r"(?<!\w)_+|_+(?!\w)|\*+|^[#>\s-]+|^\d+\.\s", "", text).replace("|", " ")
    return " ".join(text.split())


def sentences(block):
    """The sentences of block; the dots inside a Trove citation ("p. 12") end none."""
    cited = [m.group() for m in LIBRARY_RE.finditer(block)]
    parts = re.split(r"(?<=[.!?])\s+(?![(\[])", LIBRARY_RE.sub("(\0)", block))
    return [re.sub("\\(\0\\)", lambda _: cited.pop(0), part) for part in parts]


def claims_in(text, digests=(), everything=False):
    """[(claim, url)]: each sentence with a source of its own, or the whole paragraph when its
    only source stands in brackets at the end. `everything` adds the short sentences and,
    with an empty url, those that name no source."""
    out = []
    for _, body in sections(text):
        for block in blocks(body):
            urls = sources_in(block, digests)
            if len(urls) == 1 and re.search(
                    r"[.!?]\s+(?:\(\[[^\]]*\]\(\S+\)\)|" + LIBRARY_RE.pattern + r")\.?$", block):
                out.append((plain(block), urls[0]))
                continue
            # "Claim. ([source](url))" stays one piece
            for sentence in sentences(block):
                urls = sources_in(sentence, digests)
                if everything or (urls and len(plain(sentence)) >= 40):
                    out.append((plain(sentence), urls[0] if urls else ""))
    return out


def alike(one, other):
    return SequenceMatcher(None, one[0].lower(), other[0].lower(), autojunk=False).ratio()


def successors(gone, old, new):
    """The claims of the new text that stand where `gone` stood in the old one: what replaced it
    there, or the same thing said in another place. Empty when it was only taken out."""
    fresh = [claim for claim in new if claim not in old]
    found = [claim for claim in fresh if alike(gone, claim) >= ALIKE]
    for _, i1, i2, j1, j2 in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if gone in old[i1:i2]:
            here = [claim for claim in new[j1:j2] if claim in fresh and claim[1]]
            left = [claim for claim in old[i1:i2] if claim not in new]
            mine = [claim for claim in here if max(left, key=lambda other: alike(other, claim)) == gone]
            if here and not mine and not found:
                mine = [max(here, key=lambda claim: alike(gone, claim))]
            found += mine
    return list(dict.fromkeys(found))


def follow_unsupported(entries, old, new):
    """The `not found` list after a change of the text. `now` holds what stands in the place of
    the claim and is not cleared yet; the claim itself stays listed, so it cannot come back."""
    out = []
    for entry in entries:
        now = []
        for claim in map(tuple, entry["now"]):
            now += [claim] if claim in new else successors(claim, old, new)
        out.append(dict(entry, now=list(dict.fromkeys(now))))
    return out


def pick_claims(text, links, before=(), digests=(), first=()):
    """Five claims, chosen by hash and spread over the sources; a judged claim keeps its verdict.
    The claims in `first` are always among them, at the top."""
    status = {link["url"]: link["status"] for link in links}
    judged = {(c["claim"], c["url"]): c for c in before if c.get("verdict")}
    candidates = sorted(set(claims_in(text, digests)) | set(first), key=lambda c: hashlib.sha256(c[0].encode()).hexdigest())
    order = {"ok": 0, "not checked": 1}
    seen, ranked = {}, []
    for claim in candidates:
        seen[claim[1]] = seen.get(claim[1], 0) + 1
        ranked.append((claim not in first, claim not in judged, order.get(status.get(claim[1]), 2), seen[claim[1]], claim))
    ranked.sort(key=lambda item: item[:4])
    return [dict({"n": n, "claim": claim[0], "url": claim[1], "verdict": None}, **{
        key: value for key, value in judged.get(claim, {}).items() if key in ("verdict", "quote")})
        for n, (*_, claim) in enumerate(ranked[:max(CLAIMS, len(first))], 1)]


# --- the record -----------------------------------------------------------

def fingerprint(folder):
    return hashlib.sha256((Path(folder) / "research-summary.md").read_bytes()).hexdigest()


def read_checks(folder):
    path = Path(folder) / "checks.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def write_checks(folder, checks):
    (Path(folder) / "checks.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def run(folder, allow_private=False):
    text = (Path(folder) / "research-summary.md").read_text(encoding="utf-8")
    before, digests = read_checks(folder), read_digests(folder)
    places = claims_in(text, digests, everything=True)
    unsupported = follow_unsupported(before.get("unsupported", []), [tuple(p) for p in before.get("places", [])],
                                     places)
    first = {claim for entry in unsupported for claim in (*entry["now"], (entry["claim"], entry["url"]))
             if claim in places and claim[1]}
    links = check_all(links_in(text), allow_private)
    checks = {"summary": fingerprint(folder), "structure": structure_problems(text, digests),
              "links": links, "claims": pick_claims(text, links, before.get("claims", []), digests, first),
              "unsupported": unsupported, "places": places, "library": len(citations_in(text))}
    write_checks(folder, checks)
    return checks


def record_verdicts(folder, verdicts):
    checks = read_checks(folder)
    claims = {claim["n"]: claim for claim in checks.get("claims", [])}
    for item in verdicts:
        claim, verdict = claims.get(item.get("n")), item.get("verdict")
        if claim is None or verdict not in VERDICTS:
            raise ValueError(f"each verdict needs a known n and one of: {', '.join(VERDICTS)}")
        if verdict == "supported" and not str(item.get("quote") or "").strip():
            raise ValueError(f"claim {item['n']}: `supported` needs the words of the source as quote")
        claim.update(verdict=verdict, quote=item.get("quote") or "")
        if verdict == "not checked":
            continue
        pair, entries = [claim["claim"], claim["url"]], checks["unsupported"]
        for entry in entries:
            entry["now"] = [place for place in entry["now"] if place != pair]
        entries[:] = [entry for entry in entries if [entry["claim"], entry["url"]] != pair]
        if verdict == "not found":
            entries.append({"claim": pair[0], "url": pair[1], "now": [pair]})
    write_checks(folder, checks)
    return checks


def gate(folder, degraded=False):
    """What still stands between this summary and the reader. `degraded` lets through links
    that gave no answer and claims without a verdict, never a dead link, a false claim or one that
    was reworded after `not found` and not compared since."""
    folder = Path(folder)
    checks = read_checks(folder)
    if not checks:
        return ["the links were not checked: run check_links.py run"]
    if checks["summary"] != fingerprint(folder):
        return ["the summary changed after the check: run check_links.py run again"]
    problems = list(checks["structure"])
    bad = {"broken"} if degraded else {"broken", "no answer"}
    problems += [f"{link['status']} ({link['reason']}): {link['url']}"
                 for link in checks["links"] if link["status"] in bad]
    text = set(map(tuple, checks.get("places", [])))
    picked = {(claim["claim"], claim["url"]): claim for claim in checks["claims"]}
    reworded = set()
    for entry in checks["unsupported"]:
        if (entry["claim"], entry["url"]) in text:
            problems.append(f"its source does not say this: {entry['claim']}")
            continue
        for place in map(tuple, entry["now"]):
            if not place[1]:
                problems.append(f"its source did not say this, and now it names no source: {place[0]}")
            elif not picked[place]["verdict"]:
                reworded.add(picked[place]["n"])
            elif not degraded:
                problems.append(f"reworded after `not found`, and its source was not checked: {place[0]}")
    problems += [f"claim {n} was reworded after `not found` and not compared again" for n in sorted(reworded)]
    if not degraded:
        problems += [f"claim {claim['n']} was not compared with its source"
                     for claim in checks["claims"] if not claim["verdict"] and claim["n"] not in reworded]
    return problems


def summary_line(folder):
    checks = read_checks(folder)
    count = lambda items, key, value: sum(item[key] == value for item in items)
    links, claims = checks["links"], checks["claims"]
    line = (f"links: {count(links, 'status', 'ok')} answered, {count(links, 'status', 'not checked')} not checked, "
            f"{count(links, 'status', 'no answer')} without an answer; claims: "
            f"{count(claims, 'verdict', 'supported')} of {len(claims)} supported, "
            f"{count(claims, 'verdict', 'not checked') + count(claims, 'verdict', None)} not checked")
    if checks.get("library"):
        line += f"\nlibrary citations: {checks['library']}, matched with the digests, not read again unless compared above"
    for link in links:
        if link["status"] != "ok":
            line += f"\n{link['status']} ({link['reason']}): {link['url']}"
    return line


def main(argv):
    if len(argv) != 3 or argv[1] not in ("structure", "run", "verdicts"):
        print(__doc__, file=sys.stderr)
        return 2
    command, path = argv[1], Path(argv[2])
    try:
        if command == "structure":
            problems = structure_problems(path.read_text(encoding="utf-8"), read_digests(path.parent))
        elif command == "run":
            checks = run(path)
            print(summary_line(path))
            waiting = [{k: c[k] for k in ("n", "claim", "url")} for c in checks["claims"] if not c["verdict"]]
            if waiting:
                print("compare with their sources:\n" + json.dumps(waiting, ensure_ascii=False, indent=1))
            problems = [p for p in gate(path) if not p.startswith("claim ")]
        else:
            record_verdicts(path, json.loads((path / "verdicts.json").read_text(encoding="utf-8")))
            problems = gate(path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"check_links.py: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    for problem in problems:
        print(f"REPAIR: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
