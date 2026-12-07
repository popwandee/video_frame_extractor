# 🎬 Video Frame Extractor - Testing Guide

## ✅ System Status: READY
- **Flask Server**: Running on http://localhost:5000
- **YOLO Model**: Loaded and ready for detection
- **Auto-restart**: Configured for system reboot

---

## 🔧 Recent Improvements Made

### Fixed URL Processing Errors
Previously getting "unexpected token '<'" error when pasting URLs. Now the app:

1. ✅ **Supports**: Direct video file URLs (.mp4, .mov, .avi from file hosts)
2. ❌ **Blocks automatically**: YouTube, Vimeo, Facebook, TikTok links (returns helpful message)
3. 🛡️ **Detects HTML responses**: Identifies redirect/login pages before downloading
4. 🔒 **Handles 403/404 errors**: Gracefully handles access forbidden/not found

---

## 📋 Supported URL Types

### ✅ Works With:
- Direct download links: `https://example.com/video.mp4`
- File hosting sites with direct MP4 links
- Any `.mp4`, `.mov`, `.avi` URLs that serve the actual video file

### ❌ Not Supported (Need to download first):
- YouTube: `youtube.com/watch?v=...`
- Vimeo: `vimeo.com/...`
- Facebook videos
- TikTok, Instagram Reels
- Twitter/X videos
- Twitch clips
- Any embed URLs

---

## 🧪 Test Scenarios

### Scenario 1: Upload Local Video (Recommended)
```bash
1. Open http://localhost:5000
2. Click "Browse files" or drag & drop a video
3. Supported formats: MP4, AVI, MOV, MKV, WebM
4. Select detection options (Cars/Airplanes)
5. Click "Extract Frames"
```

### Scenario 2: Process Direct URL
```bash
1. Enter direct .mp4 URL in the input field
2. Must be a direct file link (not YouTube/Vimeo embed)
3. Click "Process URL" button
4. Wait for download + processing (~1-5 minutes for large files)
```

### Scenario 3: Test with Sample Videos
Download free test videos from:
- **Pixabay**: https://pixabay.com/videos/search/airplanes
- **Pexels**: Search "airplane takeoff" or "car traffic"
- **Internet Archive**: Public domain aviation footage

---

## 🎯 What Gets Detected

| Object Class | ID | Examples |
|-------------|-----|----------|
| Person | 0 | Humans walking |
| Bicycle | 1 | Bikes, cycles |
| **Car** | 2 | ✅ **DETECTED** |
| Motorcycle | 3 | Motorbikes |
| **Airplane** | 4 | ✅ **DETECTED** |
| Bus | 5 | City buses |
| Train | 6 | Trains (not in YOLO COCO standard) |
| **Truck** | 7 | ✅ **DETECTED** |
| Boat | 8 | Ships, boats |

---

## 📊 Output Details

- **Format**: PNG (or JPEG with quality setting)
- **Location**: `/home/cnx/video_frame_extractor/outputs/`
- **Naming**: `{uuid}_frame_{number}_{timestamp}.png`
- **Detection markers**: Objects marked on saved frames
- **Quality**: Configurable 1-100 (default: 85)

---

## 🚀 Quick Start Commands

### Check server status:
```bash
curl http://localhost:5000/health
```

### Restart if needed:
```bash
cd /home/cnx/video_frame_extractor && source venv/bin/activate
python app.py
```

### View logs:
```bash
tail -f /home/cnx/video_frame_extractor/flask.log
```

---

## 💡 Tips for Best Results

1. **Use HD videos** when possible (better detection)
2. **Clear lighting** improves accuracy
3. **Side/front views** of cars/airplanes detect better than top-down
4. **Longer frame intervals** catch more objects during movement
5. **Test with short clips first** before processing long files

---

## 🐛 Error Messages Explained

| Error Message | Cause | Solution |
|--------------|-------|----------|
| "unexpected token '<'" | YouTube/Vimeo URL pasted | Download video first, then upload file |
| "Access forbidden (403)" | Protected/private video | Get public/accessible URL or download locally |
| "Video not found (404)" | Invalid/deleted link | Try different source |
| "HTML page returned" | Redirect or login-required page | Download with yt-dlp first |

---

## 📞 Support Channels

If you encounter issues:
1. Check server logs: `/home/cnx/video_frame_extractor/flask.log`
2. Verify YOLO model exists: `ls /home/cnx/yolo_models/yolov8n.pt`
3. Test health endpoint: `curl http://localhost:5000/health`
4. Restart server if needed

---

## 🎬 Ready to Test!

Open **http://localhost:5000** and start extracting frames from videos containing cars or airplanes! ✈️🚗
