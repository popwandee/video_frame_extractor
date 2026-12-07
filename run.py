"""Video Frame Extractor - Main Application"""
import os
from pathlib import Path

# Add current directory to path for imports
current_dir = Path(__file__).parent.absolute()
if str(current_dir) not in str(Path('.').resolve()):
    print(f"Working from: {current_dir}")

from app import app, video_processor
from flask import send_file

# Ensure output folders exist
app.OUTPUT_FOLDER = current_dir / 'outputs'
app.OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)

if __name__ == '__main__':
    # Initialize model on startup
    try:
        from ultralytics import YOLO
        model = YOLO('/home/cnx/yolo_models/yolov8n.pt')
        print("✓ YOLOv8n model loaded")
    except Exception as e:
        print(f"⚠ Warning: Model loading issue - {e}")
        print("Application will still function but may have detection issues.")
    
    # Run Flask app
    app.run(host='0.0.0.0', port=5000, debug=True)
