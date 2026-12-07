# 🎬 YOLO Frame Extraction Testing Guide

## Test the System with Your Own Video

### Quick Start
1. Visit http://localhost:5000
2. Upload any video file containing vehicles or aircraft
3. Select detection objects (cars, airplanes)
4. Extract frames and download results

### Where to Get Test Videos

**Free Stock Footage:**
- **Pixabay**: https://pixabay.com/videos/search/airplanes
- **Pexels**: Search for "airplane" or "car traffic" 
- **Videvo**: Free stock videos with aircraft

**Public Domain Aviation:**
- Internet Archive: Public domain air travel footage
- NASA Videos: Aviation and flight safety content

### What Gets Detected

**Car/Vehicle Class (YOLO v8):**
- Cars, trucks, buses, motorcycles
- Bicycles, pedestrians
- Various vehicle types from dataset

**Airplane Class:**
- Commercial aircraft (airliners)
- Small airplanes
- Military jets (depending on model)

### Output Files
- Extracted frames saved as PNG (small size)
- Location: `/home/cnx/video_frame_extractor/outputs/`
- Filename format: `{original_name}_frame_{number}_{timestamp}.png`

### Tips for Better Detection
1. Use HD videos when possible
2. Clear lighting improves results
3. Side/front views detect better than top-down
4. Longer frames (5-10 sec intervals) catch more objects

