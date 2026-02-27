#!/bin/bash
# Async wrapper for currency rate updates
# Runs the Python updater in background so it doesn't block Claude Code startup

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
SCRIPT="$SCRIPT_DIR/../scripts/currency-updater.py"

# Read stdin (hook JSON) and save to temp file for the script
HOOK_INPUT=$(cat)
TEMP_INPUT=$(mktemp)
echo "$HOOK_INPUT" > "$TEMP_INPUT"

# Run updater in background, non-blocking
nohup python3 "$SCRIPT" \
  --project-dir "$PROJECT_DIR" \
  --hook-input "$TEMP_INPUT" \
  --async \
  > /dev/null 2>&1 &
disown

exit 0
