# Where /learn should save research

"Inference" marks my own reasoning, not a source's claim. All pages were opened on 2026-12-29.

## Trove

No book I checked by title or table of contents covers CLI output folders, and I did not search every book's text. The one relevant general point: values that differ per user or environment belong in external configuration, and not everything should be made configurable (Trove · Software, AI, Product & Platform Engineering — Combined Curated Library, p. 700).

## (a) Default location for user-facing documents

- XDG defines data (`~/.local/share`), config (`~/.config`), state (`~/.local/state`) and cache (`~/.cache`). The page defines no directory for user documents. https://specifications.freedesktop.org/basedir/latest/
- Apple: Documents is for user-generated content; support files go in `Library/Application Support`, caches in `Library/Caches`. On macOS, apps must not write to Documents, Desktop, Downloads and similar folders unless the user explicitly directs it, and Documents must not hold files the app creates and manages automatically. https://developer.apple.com/library/archive/documentation/FileManagement/Conceptual/FileSystemProgrammingGuide/FileSystemOverview/FileSystemOverview.html (archived page)
- Linux user folders are localized and the user can move them (`user-dirs.dirs`), so a literal `~/Documents` is not always right. https://wiki.freedesktop.org/Software/xdg-user-dirs/
- clig.dev: reading or writing files the user did not explicitly pass should usually be explicit. https://clig.dev/
- Claude Code: `${CLAUDE_PLUGIN_DATA}` is for dependencies, generated code and caches, and is deleted by default on uninstall. https://code.claude.com/docs/en/plugins-reference

**Recommendation.** Inference: research is a user document, so not an XDG or plugin data directory. Suggest one visible folder, for example `~/Documents/learn-research`, and create it only after the user picks it. `~/dev` is a developer habit; no source I opened supports it as a default.

## (b) Ask once or every run; precedence

- clig.dev precedence, highest first: flags, environment variables, project config, user config, system config. Settings stable between runs but differing between users: flags, probably environment variables, a config file if complex. https://clig.dev/
- pip: command line, then environment, then config files, then defaults. https://pip.pypa.io/en/stable/topics/configuration/
- Keeper Commander, for its data folder: `--data-dir`, `KEEPER_DATA_HOME`, `XDG_DATA_HOME`, `~/.keeper`. https://docs.keeper.io/en/keeperpam/commander-cli/commander-installation-setup/configuration/configure-default-working-directory
- Debian debconf remembers answers and does not ask again on reinstall; `dpkg-reconfigure` asks again. https://manpages.debian.org/bookworm/debconf-doc/debconf.7.en.html
- Claude Code `userConfig` supports a `directory` type, prompts when the plugin is enabled, saves non-sensitive values in `settings.json`, shows them in `/config` (v2.1.269+), and substitutes `${user_config.KEY}` into skill content. A `default` is used when the user gives nothing. https://code.claude.com/docs/en/plugins-reference

**Recommendation.** Ask once, remember, and say how to change it. Order: per-run flag, environment variable, saved setting, then ask. Inference: the built-in default is only the first suggestion in the question, never a silent fallback. A `userConfig` directory field with no `default` is the native place to save it. Not verified: what an unset value substitutes to in skill text, and whether existing installs are prompted after an update. Test both.

## (c) When no one can answer

- clig.dev: prompt only when stdin is a terminal; never require a prompt; always offer a flag; with `--no-input`, do not prompt; if input is required, fail and name the flag. https://clig.dev/
- debconf's noninteractive mode takes the opposite route and uses default answers. https://manpages.debian.org/bookworm/debconf-doc/debconf.7.en.html
- Claude Code: `--permission-prompts none` removes `AskUserQuestion`, and `dontAsk` mode denies it. https://code.claude.com/docs/en/headless
- `AskUserQuestion` is not available in subagents spawned with the Agent tool. https://code.claude.com/docs/en/agent-sdk/user-input
- With `askUserQuestionTimeout` set, an unanswered question closes and Claude proceeds on its own judgment. (Trove · Claude Code Docs — Community Mirror (Personal Reference), p. 128)

**Recommendation.** Inference: settle the folder before research starts, so no work is spent that cannot be saved. If flag, environment and saved setting are all empty and no one can answer, create nothing, stop and name the flag and variable. A timed-out question is not an answer. The exception is an existing old folder, see (d).

## (d) Existing data in the old default

- pip still loads its legacy per-user file if it exists, and on macOS picks a location by which directory already exists. https://pip.pypa.io/en/stable/topics/configuration/
- git reads both the XDG and `~/.gitconfig` files; `--global` writes to the XDG one only if it exists and `~/.gitconfig` does not. https://git-scm.com/docs/git-config
- Keeper keeps `~/.keeper` as the lowest fallback so existing installs keep working; the page says nothing about moving files. https://docs.keeper.io/en/keeperpam/commander-cli/commander-installation-setup/configuration/configure-default-working-directory
- clig.dev: keep changes additive and warn before a non-additive one. https://clig.dev/

The pip and git examples are config files, not user documents.

**Recommendation.** Inference: never move or delete automatically. If `~/dev/learn-research` exists and nothing is saved, offer it first as "keep using this" and save the answer. If no one can answer, keep using it and say so, since this creates no new folder. If the user picks another folder, say the old files stay where they are; move them only on an explicit yes.

## Not found

- A standard for the default folder of CLI-generated documents.
- A source that compares ask-once with ask-every-run.
- Guidance on migrating user documents (as opposed to config) when a location becomes configurable.
- The Arch wiki XDG page was blocked to automated fetching and is not used.
