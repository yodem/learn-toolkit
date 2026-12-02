#!/usr/bin/env bash
# Point this clone at the tracked hooks (local config only).
set -euo pipefail
cd "$(dirname "$0")/.."
git config core.hooksPath .githooks
echo "hooks installed: core.hooksPath=.githooks"
