#!/bin/bash
# Update the app from origin/main and restart it. Used by the CD workflow and by hand.
set -euo pipefail
cd "$(dirname "$0")"

SERVICE="VIDEO-FRAME-EXTRACTOR.service"

echo "=== Updating Video Frame Extractor ==="

echo "[1/5] Downloading latest code..."
git fetch origin
git pull --ff-only origin main

echo "[2/5] Locating virtualenv..."
PYTHON=""
for dir in .venv venv; do
    [ -x "$dir/bin/python" ] && { PYTHON="$dir/bin/python"; break; }
done
[ -n "$PYTHON" ] || { echo "No .venv or venv found; create one first." >&2; exit 1; }

echo "[3/5] Updating Python dependencies..."
"$PYTHON" -m pip install -q -r requirements.txt

echo "[4/5] Checking Python syntax and tests..."
"$PYTHON" -m compileall -q app.py fetch.py run.py
"$PYTHON" -m unittest discover -s tests -t . 2>&1 | tail -3

echo "[5/5] Restarting the app..."
if systemctl --user cat "$SERVICE" >/dev/null 2>&1; then
    systemctl --user restart "$SERVICE"
else
    bash boot_start.sh
fi

PORT=5000
[ -f .env ] && PORT=$(grep -E '^PORT=' .env | cut -d= -f2 || echo 5000)
PORT=${PORT:-5000}
for _ in $(seq 1 30); do
    code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/health" || true)
    # 401 = up, waiting for the login the app requires
    if [ "$code" = "200" ] || [ "$code" = "401" ]; then
        echo "=== Update completed: app is answering on port $PORT (HTTP $code) ==="
        exit 0
    fi
    sleep 2
done
echo "App did not answer after restart." >&2
systemctl --user status "$SERVICE" --no-pager 2>&1 | tail -10 >&2 || true
exit 1
