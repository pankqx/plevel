#!/usr/bin/env bash
# Starts Plevel on its own, so closing this terminal does not close the app.
#   ./run.sh          start it (or bring the open window to the front)
#   ./run.sh --here   stay attached to this terminal and show messages (for development)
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
# The menu entry of an older version still shows the old logo
if grep -qs "plevel.svg" "$HOME/.local/share/applications/plevel.desktop"; then
    ./launcher.sh
fi
if [ "${1:-}" = "--here" ]; then
    shift
    exec .venv/bin/python -m plevel "$@"
fi
LOG="${XDG_STATE_HOME:-$HOME/.local/state}/plevel/plevel.log"
mkdir -p "$(dirname "$LOG")"
# setsid gives Plevel a session of its own: the terminal's "hang up" no longer reaches it
setsid .venv/bin/python -m plevel "$@" >"$LOG" 2>&1 </dev/null &
PID=$!
sleep 1.5
if ! kill -0 "$PID" 2>/dev/null && ! wait "$PID"; then
    echo "Plevel could not start. The reason:" >&2
    tail -n 15 "$LOG" >&2
    exit 1
fi
