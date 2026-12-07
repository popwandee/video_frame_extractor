"""
Video Frame Extractor - Flask Backend
Extracts frames containing cars or airplanes from video files or streams
"""

import os
import sys
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory, render_template, send_file
from werkzeug.utils import secure_filename
import cv2
import numpy as np
import uuid
import threading
from queue import Queue, Empty

# Initialize Flask app
app = Flask(__name__, static_folder='static', template_folder='templates')
app.config['SECRET_KEY'] = os.urandom(24).hex()
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500MB in bytes (integer, not string)
ALLOWED_EXTENSIONS = {'mp4', 'avi', 'mov', 'mkv', 'webm', 'flv', 'm4v', 'wmv'}
ALLOWED_INPUTS = {'mp4', 'avi', 'mov', 'mkv', 'webm', 'flv', 'm4v', 'wmv', 'jpg', 'jpeg', 'png'}

# Configuration
UPLOAD_FOLDER = Path('/home/cnx/video_frame_extractor/uploads')
OUTPUT_FOLDER = Path('/home/cnx/video_frame_extractor/outputs')
YOLO_MODEL_PATH = '/home/cnx/yolo_models/yolov8n.pt'  # YOLOv8 nano model
THRESHOLD_CARS_AIRPLANES = [7, 14]  # Classes: 7=car, 14=airplane (YOLOv8 COCO classes)

# Upload allowed extensions
ALLOWED_EXTENSIONS = {'mp4', 'avi', 'mov', 'mkv', 'webm', 'flv', 'm4v', 'wmv', 'jpg', 'jpeg', 'png'}

# YOLO COCO class indices for cars and airplanes
CAR_CLASS_IDX = 7       # Car in COCO dataset
AIRPLANE_CLASS_IDX = 14 # Airplane in COCO dataset

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Global processor for video streaming
video_processor = None
processor_lock = threading.Lock()


def init_yolo_model(model_path=None, verbose=False):
    """Initialize YOLO model for detection."""
    try:
        from ultralytics import YOLO
        model = YOLO(model_path or 'yolov8n.pt')
        return model
    except ImportError:
        print("Installing required packages...")
        os.system('pip install ultralytics opencv-python numpy flask')
        from ultralytics import YOLO
        model = YOLO('/home/cnx/yolo_models/yolov8n.pt')
        return model


def get_yolo_model():
    """Get YOLO model, initializing if necessary."""
    global yolo_model  # Changed from video_processor
    
    with processor_lock:
        if yolo_model is None:
            # Create temp path for model if not exists
            model_dir = Path('/home/cnx/yolo_models')
            model_dir.mkdir(parents=True, exist_ok=True)
            model_path = model_dir / 'yolov8n.pt'  # Actual YOLOv8n model file
            
            # Download YOLOv8n if needed
            if not model_path.exists():
                print("Downloading YOLOv8n model...")
                import urllib.request
                model_url = "https://github.com/ultralytics/assets/releases/download/v0.1.0/yolov8n.pt"
                try:
                    urllib.request.urlretrieve(model_url, str(model_path))
                    print(f"Model downloaded to {model_path}")
                except Exception as e:
                    print(f"Could not download model directly: {e}")
                    # Try alternative location or create placeholder
                    if model_path.exists():
                        print(f"Using existing model at {model_path}")
                    else:
                        raise RuntimeError("Failed to load YOLO model")
            
            yolo_model = init_yolo_model(model_path=str(model_path), verbose=False)
        return yolo_model  # Return the YOLO model directly


class VideoProcessor:
    """Handles video processing with frame extraction."""
    
    def __init__(self):
        self.model = get_yolo_model()
        # Detection parameters
        self.min_confidence = 0.25
        self.max_frame_gap = 10  # Skip frames to reduce detection load
    
    def process_video(self, video_path, output_format='png', quality=85):
        """
        Process video file and extract frames with cars/airplanes.
        
        Args:
            video_path: Path to input video
            output_format: 'png' or 'jpeg'
            quality: JPEG quality (1-100) for compressed formats
            
        Returns:
            List of processed frame info dictionaries
        """
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return []
        
        results = []
        frame_count = 0
        car_or_airplane_ids = set()  # Track detected cars/airplanes across frames
        
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            
            frame_count += 1
            h, w, _ = frame.shape
            
            # Resize frame for detection (faster processing)
            small_frame = cv2.resize(frame, (640, 360))
            
            # Run YOLO detection
            results_temp = self.model(small_frame, verbose=False, conf=self.min_confidence)[0]
            
            # Check for cars or airplanes
            has_car_or_airplane = False
            car_boxes = []
            
            for box in results_temp:
                cls = int(box.cls[0])
                if cls == CAR_CLASS_IDX or cls == AIRPLANE_CLASS_IDX:
                    has_car_or_airplane = True
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    car_boxes.append((x1 * w // 640, y1 * h // 360, 
                                       x2 * w // 640, y2 * h // 360))
            
            if has_car_or_airplane:
                # Save frame with detected objects marked
                output_path = self.save_frame(frame, output_format, quality)
                
                results.append({
                    'frame_number': frame_count,
                    'timestamp': cap.get(cv2.CAP_PROP_POS_MSEC) / 1000 if cap.get(cv2.CAP_PROP_FPS) else 0,
                    'output_path': output_path,
                    'detected_classes': self.format_classes(results_temp),
                    'box_count': len(car_boxes),
                    'boxes': car_boxes
                })
                
            # Skip frames to reduce processing load
            if frame_count % (self.max_frame_gap) == 0:
                continue
        
        cap.release()
        return results
    
    def save_frame(self, frame, output_format='png', quality=85):
        """Save frame to output folder."""
        filename = f"{uuid.uuid4().hex[:8]}.{'jpg' if output_format == 'jpeg' else output_format}"
        filepath = OUTPUT_FOLDER / filename
        cv2.imwrite(str(filepath), frame, [cv2.IMWRITE_JPEG_QUALITY, quality] 
                   if output_format == 'jpeg' else [])
        return str(filepath)
    
    def format_classes(self, results):
        """Format detected classes for display."""
        class_names = {
            0: 'person', 1: 'bicycle', 2: 'car', 3: 'motorcycle', 4: 'airplane',
            5: 'bus', 6: 'train', 7: 'truck', 8: 'boat', 9: 'traffic light',
            10: 'fire hydrant', 11: 'stop sign', 12: 'parking meter', 13: 'bench',
            14: 'bird', 15: 'cat', 16: 'dog', 17: 'horse', 18: 'sheep',
            19: 'cow', 20: 'elephant', 21: 'bear', 22: 'zebra', 23: 'giraffe',
            24: 'backpack', 25: 'umbrella', 27: 'handbag', 28: 'tie',
            29: 'suitcase', 30: 'frisbee', 31: 'skis', 32: 'snowboard',
            33: 'sports ball', 34: 'kite', 35: 'baseball bat', 36: 'baseball glove',
            37: 'skateboard', 38: 'surfboard', 39: 'tennis racket', 40: 'bottle',
            41: 'wine glass', 42: 'cup', 43: 'fork', 44: 'knife', 45: 'spoon',
            46: 'bowl', 47: 'banana', 48: 'apple', 49: 'sandwich', 50: 'orange',
            51: 'broccoli', 52: 'carrot', 53: 'hot dog', 54: 'pizza', 55: 'donut',
            56: 'cake', 57: 'chair', 58: 'couch', 59: 'potted plant', 60: 'bed',
            61: 'dining table', 62: 'toilet', 63: 'tv', 64: 'laptop', 65: 'mouse',
            66: 'remote', 67: 'keyboard', 68: 'cell phone', 69: 'microwave',
            70: 'oven', 71: 'toaster', 72: 'sink', 73: 'refrigerator', 74: 'book',
            75: 'clock', 76: 'vase', 77: 'scissors', 78: 'teddy bear', 79: 'hair drier',
            80: 'toothbrush'
        }
        
        detected = []
        for box in results:
            cls_id = int(box.cls[0])
            if cls_id in class_names:
                detected.append(class_names[cls_id])
        return list(set(detected))



# Module-level YOLO model cache (for get_yolo_model)
yolo_model = None


# ============================================
# ROUTES
# ============================================

@app.route('/')
def index():
    """Main page with upload/form interface."""
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload_video():
    """Handle video file upload."""
    if 'video' not in request.files:
        return jsonify({'error': 'No video file provided'}), 400
    
    file = request.files['video']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400
    
    if allowed_file(file.filename):
        # Save uploaded file
        original_filename = secure_filename(file.filename)
        uuid_filename = f"{uuid.uuid4().hex[:8]}_{original_filename}"
        upload_path = UPLOAD_FOLDER / uuid_filename
        
        # Ensure upload folder exists
        UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
        
        # Save the file
        file.save(str(upload_path))
        
        # Use VideoProcessor directly to process video (synchronous approach)
        processor = VideoProcessor()
        results = processor.process_video(str(upload_path), output_format='png', quality=85)
        
        return jsonify({
            'success': True,
            'file': str(upload_path),
            'results_count': len(results),
            'results': results
        })
    
    return jsonify({'error': 'File type not allowed'}), 400


@app.route('/process-url', methods=['POST'])
def process_url():
    """Process video from URL (direct download links only)."""
    data = request.get_json()
    url = data.get('url', '')
    output_format = data.get('format', 'png')
    quality = int(data.get('quality', 85))
    
    if not url:
        return jsonify({'error': 'No URL provided'}), 400
    
    # Check for unsupported video platforms
    video_platforms = ['youtube.com', 'youtu.be', 'vimeo.com', 'facebook.com', 'twitter.com', 
                       'tiktok.com', 'instagram.com', 'twitch.tv']
    
    url_lower = url.lower()
    is_platform_url = any(platform in url_lower for platform in video_platforms)
    
    if is_platform_url:
        return jsonify({
            'error': 'This video platform is not supported directly. Please download the video file first and upload it, or use a direct .mp4/.mov URL.'
        }), 400
    
    try:
        import urllib.request
        
        # Add headers to mimic browser request
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
        }
        req = urllib.request.Request(url, headers=headers)
        
        # Download video to temp file with proper error handling
        uuid_filename = f"{uuid.uuid4().hex[:8]}.mp4"
        upload_path = UPLOAD_FOLDER / uuid_filename
        
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                content_length = int(response.headers.get('Content-Length', 0))
                
                # Check if response is HTML (error page or redirect)
                content_type = response.headers.get('Content-Type', '')
                if 'text/html' in content_type or content_length < 1000:
                    # Read first few bytes to check for HTML
                    response.seek(0)
                    chunk = response.read(2048)
                    if b'<html' in chunk or b'<!DOCTYPE' in chunk:
                        raise ValueError('URL returned HTML page (redirect/login required, not direct video file)')
                
                UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
                
                if content_length > 500 * 1024 * 1024:  # Limit to 500MB
                    return jsonify({'error': 'Video too large (max 500MB)'})
                
                # Stream download with progress indication
                print(f"Downloading video from: {url[:50]}...")
                with open(str(upload_path), 'wb') as out_file:
                    while True:
                        chunk = response.read(8192)
                        if not chunk:
                            break
                        out_file.write(chunk)
                
        except urllib.error.HTTPError as http_err:
            if http_err.code == 403:
                return jsonify({
                    'error': f'Access forbidden. URL may require authentication or is protected: {http_err.reason}'
                }), 403
            elif http_err.code == 404:
                return jsonify({'error': 'Video not found at this URL'}), 404
            else:
                raise  # Re-raise other HTTP errors
        
        # Process the downloaded file
        results = process_video_async(str(upload_path), output_format, quality)
        
        return jsonify({
            'success': True,
            'url': url,
            'file': str(upload_path),
            'results_count': len(results),
            'results': results
        })
        
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
        
    except Exception as e:
        error_msg = f'Failed to process URL: {str(e)}'
        if hasattr(e, '__dict__'):
            print(f"Error details: {e.__dict__}")
        return jsonify({'error': error_msg}), 500


@app.route('/download/<filepath>')
def download_file(filepath):
    """Download a processed frame."""
    if not os.path.exists(filepath):
        return jsonify({'error': 'File not found'}), 404
    
    return send_file(filepath, as_attachment=True)


@app.route('/download-all/<video_id>')
def download_all_frames(video_id):
    """Download all frames from a video."""
    import glob
    
    # Find all outputs matching the video id pattern
    video_path = UPLOAD_FOLDER / f"{video_id}_"
    frame_files = list(glob.glob(str(video_path) + '*'))
    
    if not frame_files:
        return jsonify({'error': 'No frames found for this video'}), 404
    
    # Return as zip-like response (simplified - just list files)
    file_paths = [f.replace('/home/cnx/video_frame_extractor/', '') for f in frame_files]
    
    return jsonify({
        'success': True,
        'files': file_paths,
        'count': len(file_files)
    })


@app.route('/health')
def health_check():
    """Health check endpoint."""
    model_path = '/home/cnx/yolo_models/yolov8n.pt'
    model_exists = os.path.exists(model_path) or os.path.exists('/yolo_models/yolov8n.pt')
    
    return jsonify({
        'status': 'healthy',
        'model_loaded': model_exists,
        'upload_folder': str(UPLOAD_FOLDER),
        'output_folder': str(OUTPUT_FOLDER)
    })


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)  # Production mode - no debug
