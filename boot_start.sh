#!/bin/bash
# Start (or restart) the web app in the background.
# For network access set HOST and APP_PASSWORD in the environment or in .env.
set -e
cd "$(dirname "$0")"
[ -f .env ] && { set -a; . ./.env; set +a; }
PYTHON=python3
for dir in .venv venv; do [ -x "$dir/bin/python" ] && { PYTHON="$dir/bin/python"; break; }; done

[ -f app.pid ] && kill "$(cat app.pid)" 2>/dev/null && sleep 2
nohup "$PYTHON" app.py > flask.log 2>&1 &
PID=$!
echo "$PID" > app.pid
sleep 5
if ! kill -0 "$PID" 2>/dev/null; then
    echo "❌ The app did not start:"; tail -5 flask.log; exit 1
fi
echo "✅ Started (PID $PID) on port ${PORT:-5000}. Log: flask.log"
