#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"
if [ ! -x .venv/bin/python ]; then
    echo "Run ./install.sh first." >&2
    exit 1
fi
# After a git pull the list of parts may have changed: install what is missing, once.
# If that fails (no internet), Plevel still starts and only the new features are missing.
if ! cmp -s requirements.txt .venv/installed.txt; then
    echo "==> Updating Plevel's parts"
    .venv/bin/pip install -q -r requirements.txt && cp requirements.txt .venv/installed.txt
fi
exec .venv/bin/python -m plevel "$@"
