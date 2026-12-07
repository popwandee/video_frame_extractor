#!/bin/bash
# Auto-start script for Hermes + Ollama + Video Frame Extractor web app
# Runs at system reboot or on-demand

set -e

echo "🚀 Starting Video Frame Extractor services..."

# 1. Start the Flask web app
cd /home/cnx/video_frame_extractor
if [ -d "venv" ]; then
    source venv/bin/activate
else
    echo "⚠️ Creating virtual environment first..."
    python3 -m venv venv
fi

# Export flask log to file
echo "" > /home/cnx/video_frame_extractor/flask.log

# Start Flask app in background with notify
nohup python app.py >> /home/cnx/video_frame_extractor/flask.log 2>&1 &
FLASK_PID=$!
echo "✅ Flask web app started (PID: $FLASK_PID)"

echo ""
echo "🎉 All services starting sequence complete!"
echo ""
echo "Access the app at: http://localhost:5000"
echo "Check logs at: /home/cnx/video_frame_extractor/flask.log"
echo ""
echo "To check status later:"
echo "  curl http://localhost:5000/health"
echo ""
