# Phases 3-6: NotebookLM and companion visuals

Loaded by SKILL.md before Phase 3.

### Phase 3-5: NotebookLM (optional)

Phases 3, 4, and 5 are **one unit**. They skip together, with a single notice, when
either is true:

- `HAS_NOTEBOOKLM` is false (Phase 0), or
- `--no-notebook` was passed.

When skipped, emit exactly:

> NotebookLM not available — skipping the notebook package. Research, local files and
> the Trove offer are unaffected.

Omit the NotebookLM notebook and NotebookLM artifact tables from the final report and continue straight to
Phase 6. **Never stop the workflow because NotebookLM is missing or skipped.**

When available, consult `${CLAUDE_SKILL_DIR}/references/notebooklm-loading.md` for
notebook-creation strategy, source-addition patterns, and the 98-source overflow
threshold (read `notebooks[-1]` from the topic-scoped state file, not the old unscoped
path), and `${CLAUDE_SKILL_DIR}/references/artifact-generation.md` for exact tool-call
signatures.

**Phase 3 — Load into NotebookLM:**
1. Create notebook `[Topic] - Core Learning`, unless Phase 1b already created it (either lane; `notebooks[-1]` in the state file) — then reuse it and keep counting from `total_sources`.
2. Add Trove sources first (`wait=false`, title `"Library: [Item Title]"`) if any.
3. Add remaining URL/primary-text sources (`wait=false`).
4. Add the research summary as a text source (`wait=true`).
5. Update the state file's `notebooks[]` and `total_sources` after each addition.
6. Overflow to a new notebook when the running count reaches 98.

**Phase 4 — Generate Artifacts:** create podcast, infographic, mind map, flashcards, and
study guide in parallel (`confirm=true` on each), all using
`language=<resolved domain language>` from Phase 0.5 — never a hardcoded value. The
podcast's, infographic's, and study guide's `focus_prompt` each follow the resolved
domain's `## Output Settings` → NotebookLM artifact focus line (implementation-oriented
for `tech`; argument structure for `philosophy`; text-and-commentary for `judaism`) —
never send the `tech`-framed brief to another domain. See the domain-adapted brief
tables in `artifact-generation.md`.

**Phase 5 — Poll and Report:** poll `studio_status` every 30 seconds (max 10 polls / 5
minutes) until every artifact is `completed` or `failed`.

**Verification gate (when this unit runs):** all `studio_create` calls returned artifact
IDs; polling ends with every artifact reported `completed` or `failed`, never left
`in_progress` in the final summary.

### Phase 6: Companion Visuals

#### 6a: ASCII Diagram — always

Using the Phase 2 synthesis, render an ASCII diagram inline in the terminal that explains
the **basics** — how the core pieces relate or how one thing flows through them. Prefer
a concept map, flowchart or architecture sketch over a comparison table. Unicode
box-drawing characters, width under 100 chars.

#### 6b: Learning Page — Artifact, every domain

Build one HTML learning page from the Phase 2 synthesis and the ranked digests, and
publish it as a Claude Code Artifact. Do not delegate to any other HTML-generating skill.

**Before writing**, call `Artifact` with `action: "quickstart"` and `intent: "other"`, and
follow the design contract it returns (title, theming, libraries, layout). Do not
re-specify those rules here.

**Page structure — three sections, in this order, never reordered:**

1. **Basics** — open with two or three sentences a newcomer can follow: what the subject
   is and what problem it solves. Then the core terms as a short glossary (each defined in
   plain words before any later section uses it), one mental model or analogy, the 6a
   diagram redrawn as inline SVG or HTML, and one minimal worked example. No numbers,
   benchmarks or tables here.
2. **Advanced usage** — patterns, tradeoffs, pitfalls and edge cases, each tied back to a
   term from the Basics. A table is allowed here only after the prose that explains
   what it compares; every number states what it measures and why it matters.
3. **Related research** — the ranked sources (title linked to URL or citation, its
   `kind`, one line on why it matters, its key claims), where sources disagree, and open
   questions to explore next.

Add a short contents list at the top linking the three sections. What each tier means
for this subject comes from the resolved domain's `## Output Settings` → Learning ladder
line.
Write the page in `$LANGUAGE`. The publish step supplies the `<html>`/`<head>`/`<body>`
skeleton, so for a right-to-left language (`he`) put `lang="he" dir="rtl"` on the page's
outermost wrapper element instead of on `<html>`.

**Write, then publish:**

1. Write the page to `$HOME/dev/learn-research/learn-$TOPIC_SLUG/learning-page.html` —
   the durable copy, kept whatever happens next.
2. If `HAS_ARTIFACT`: publish it with `Artifact` (`file_path` set to that file, an
   `icon` such as `book`, a one-sentence `description`). If the publish is refused
   because the file is outside the allowed directories, copy it into the session
   scratchpad directory and publish that copy instead.
3. If `HAS_ARTIFACT` is false or the publish fails, keep the local file and report its
   path — never stop the workflow over it.

**Verification gate:** 6a produced a rendered diagram. 6b wrote `learning-page.html` with
the three sections in order and either published it (artifact URL in hand) or reported
the local path with the reason it was not published.

NotebookLM notebooks cap at 100 sources. Track the running count in the state file and overflow to a new notebook before the cap is hit (see `notebooklm-loading.md`).
