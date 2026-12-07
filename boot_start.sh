#!/bin/bash
# Startup script for auto-boot execution
set -e

echo "=== Auto-starting Video Frame Extractor ==="

cd /home/cnx/video_frame_extractor

# Activate virtual environment
if [ -d "venv" ] && [ ! -f ".hermes_skip_venv" ]; then
    source venv/bin/activate
fi

# Kill any existing instance
pkill -f "python.*app.py" 2>/dev/null || true

sleep 2

# Start new instance
nohup python app.py > flask.log 2>&1 &
START_PID=$!
echo "Started Flask app (PID: $START_PID)"

# Wait for health check
for i in {1..30}; do
    if curl -s http://localhost:5000/health > /dev/null 2>&1; then
        echo "✅ Service is ready at http://localhost:5000"
        exit 0
    fi
    sleep 1
done

echo "⚠️  Warning: Service may take longer to start on first boot"
exit 0
