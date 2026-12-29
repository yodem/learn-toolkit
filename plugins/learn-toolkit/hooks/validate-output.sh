#!/usr/bin/env bash
# validate-output.sh
# PostToolUse hook: validates files written by learn-toolkit have correct structure.
# Reads tool use JSON from stdin. Exit 0 to allow, exit 2 to block with message.

set -euo pipefail

INPUT=$(cat)

FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // .tool_input.path // ""' 2>/dev/null || true)

# Only validate learn-toolkit outputs: research files, or a topic-scoped state file.
# The user chooses where research is kept, so a research folder is known by its shape.
case "$FILE_PATH" in
  /tmp/learn-workflow-state-*.json) ;;
  */README.md | */research-summary.md)
    FOLDER=${FILE_PATH%/*}
    [[ "${FOLDER##*/}" == learn-* && -d "$FOLDER/sources" && -f "$FOLDER/digests.json" ]] || exit 0
    ;;
  *) exit 0 ;;
esac

# Validate README.md has a top-level heading
if [[ "$FILE_PATH" == */README.md ]]; then
  if ! grep -q "^#" "$FILE_PATH" 2>/dev/null; then
    echo "ERROR: $FILE_PATH is missing a top-level heading" >&2
    exit 2
  fi
fi

# Validate research-summary.md: the three sections, and a source for what they say.
# Length is no measure. The same check runs again in state.py, so a machine without
# python3 loses only the early warning.
if [[ "$FILE_PATH" == */research-summary.md ]] && command -v python3 >/dev/null 2>&1; then
  CHECK="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/skills/learn/scripts/check_links.py"
  if ! PROBLEMS=$(python3 "$CHECK" structure "$FILE_PATH" 2>&1); then
    printf 'ERROR: %s needs repair\n%s\n' "$FILE_PATH" "$PROBLEMS" >&2
    exit 2
  fi
fi

# Validate topic-scoped workflow state JSON
if [[ "$FILE_PATH" == /tmp/learn-workflow-state-*.json ]]; then
  if ! jq empty "$FILE_PATH" 2>/dev/null; then
    echo "ERROR: $FILE_PATH is not valid JSON" >&2
    exit 2
  fi
  for KEY in topic domain notebooks total_sources local_path; do
    if ! jq -e "has(\"$KEY\")" "$FILE_PATH" >/dev/null 2>&1; then
      echo "ERROR: $FILE_PATH is missing required key: $KEY" >&2
      exit 2
    fi
  done
  # The Trove ids: `trove` today, `candlekeep` in files from 2.5.2 and older.
  if ! jq -e '[.trove, .candlekeep] | all(. == null or type == "object")' "$FILE_PATH" >/dev/null 2>&1; then
    echo "ERROR: $FILE_PATH: trove (or the older candlekeep) must be an object" >&2
    exit 2
  fi
fi

exit 0
