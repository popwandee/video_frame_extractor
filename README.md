# Video Frame Extractor - Car & Airplane Detection

A web application that extracts video frames containing cars or airplanes using YOLOv8 object detection.

## Features

- **Upload local videos** - Drag & drop or browse for video files (MP4, AVI, MOV, MKV, WebM)
- **Process URLs** - Enter direct video stream links (up to 500MB)
- **Object Detection** - Detects cars (class 7) and airplanes (class 14) from COCO dataset
- **Frame Extraction** - Saves detected frames as PNG or JPEG with optimized quality settings
- **Download Options** - Download individual frames or all extracted frames

## Project Structure

```
video_frame_extractor/
├── app.py                 # Flask backend with video processing logic
├── run.py                 # Simplified entry point
├── requirements.txt       # Python dependencies
├── templates/
│   └── index.html         # Main web interface
├── static/
│   ├── css/
│   │   └── style.css      # Stylesheet
│   └── js/
│       └── app.js         # Frontend JavaScript
├── uploads/               # Uploaded video files
└── outputs/               # Extracted frame output directory

Models:
└── yolo_models/
    └── yolov8n.pt         # YOLOv8 nano model (~6MB)
```

## Requirements

- Python 3.7+ (tested on 3.14)
- Flask, Ultralytics, OpenCV, NumPy

## Setup

### Installation

```bash
cd video_frame_extractor
pip install -r requirements.txt
```

### Start Server

```bash
python app.py
# or
python run.py
```

The server will start on `http://localhost:5000`

## Usage

1. **Upload a Video**
   - Drag & drop or click to browse
   - Supported formats: MP4, AVI, MOV, MKV, WebM, JPG, PNG

2. **Process from URL**
   - Paste direct video URL (or YouTube stream link)
   - Select output format (PNG/JPEG)
   - Set quality (1-100 for JPEG)

3. **Configure Detection**
   - Enable/disable car detection
   - Enable/disable airplane detection
   - Minimum confidence threshold defaults to 25%

4. **Results**
   - Frames are saved to `/outputs/` folder
   - Click to view or download individual frames
   - "Download All" button to get all extracted frames

## Detection Classes (COCO)

- **Car**: Class 7 🚗
- **Airplane**: Class 14 ✈️

Other detectable objects: person, bicycle, motorcycle, bus, train, truck, boat, etc.

## Output

- PNG files (high quality, larger size)
- JPEG files (85% default quality for smaller files)
- Saved to: `/home/cnx/video_frame_extractor/outputs/`
- Filename format: `{uuid}.png` or `{uuid}.jpg`

## API Endpoints

- `GET /` - Main web interface
- `POST /upload` - Process uploaded video file
- `POST /process-url` - Process URL-based video
- `GET /health` - Health check endpoint
- `GET /download/<filepath>` - Download single frame
- `GET /download-all/<video_id>` - Get all frames from a video

## Configuration in app.py

```python
UPLOAD_FOLDER = Path('/home/cnx/video_frame_extractor/uploads')
OUTPUT_FOLDER = Path('/home/cnx/video_frame_extractor/outputs')
YOLO_MODEL_PATH = '/home/cnx/yolo_models/yolov8n.pt'
MIN_CONFIDENCE = 0.25
MAX_FRAME_GAP = 10  # Frames to skip between detection
```

## Troubleshooting

### Model not found
Download YOLOv8n: `wget https://ultralytics.com/assets/yolov8n.pt -O yolo_models/yolov8n.pt`

### Port already in use
Change port in app.run() or kill process on port 5000

### Large videos timeout
Increase processing time or sample fewer frames

## License

MIT License - Free for personal and commercial use
