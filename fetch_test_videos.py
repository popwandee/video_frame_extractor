#!/usr/bin/env python3
"""
Test script to fetch sample aviation videos for YOLO frame extraction testing.
Downloads sample clips from various public sources that contain cars/airplanes.
"""

import requests
from pathlib import Path
import sys

UPLOAD_DIR = Path("/home/cnx/video_frame_extractor/uploads")
OUTPUT_DIR = Path("/home/cnx/video_frame_extractor/outputs")
APP_DIR = Path("/home/cnx/video_frame_extractor")

def download_sample_video(name, source_url):
    """Download a sample video from source"""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    
    try:
        print(f"⬇️  Downloading: {name}")
        print(f"   Source: {source_url}")
        
        response = requests.get(source_url, stream=True, timeout=60)
        
        if response.status_code == 200:
            filename = name.replace("/", "_").replace("\\", "_") + ".mp4"
            filepath = UPLOAD_DIR / filename
            
            with open(filepath, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            file_size = filepath.stat().st_size
            size_mb = file_size / (1024 * 1024)
            print(f"✅ Downloaded: {filepath.name} ({size_mb:.1f} MB)")
            return True
        else:
            print(f"❌ HTTP {response.status_code}: Failed to download")
            return False
            
    except Exception as e:
        print(f"⚠️  Error downloading {name}: {e}")
        return False

def main():
    print("=" * 70)
    print("🎬 SAMPLE VIDEO TEST FETCHER")
    print("   YOLO Frame Extraction Test Suite")
    print("=" * 70)
    print()
    
    # Define sample video sources (you can add more URLs)
    samples = [
        {
            "name": "Sample aviation test (if URL works)",
            "url": None,  # Will be provided by user
            "contains": ["airplane", "car"]
        }
    ]
    
    print("📋 AVAILABLE TEST STRATEGIES:")
    print()
    
    print("1. ✅ UPLOAD YOUR OWN VIDEO")
    print("   - Use the web app at http://localhost:5000")
    print("   - Click 'Choose File' to upload any video")
    print("   - Select 'Cars' and/or 'Airplanes' detection")
    print()
    
    print("2. 🌐 PROCESS VIDEO URL (if direct link)")
    print("   - Paste a YouTube, Vimeo, or direct .mp4 link")
    print("   - Max 500MB for direct file links")
    print()
    
    print("3. 🔗 DOWNLOAD SAMPLES FROM SOURCES:")
    print("   a) Pixabay Aviation Videos:")
    print("      https://pixabay.com/videos/search/airplanes")
    print("      → Select any HD clip and download manually")
    print()
    print("   b) Internet Archive Air Travel Footage:")
    print("      https://archive.org/details/PublicDomainCc0AirTravelStockVideoFootage")
    print("      → Download 'Flight between Charleston & Miami' (~40 MB)")
    print()
    print("   c) Wikimedia Commons Aviation Videos:")
    print("      https://commons.wikimedia.org/wiki/Category:Videos_of_airplanes")
    print()
    
    print("=" * 70)
    print("💡 RECOMMENDED WORKFLOW:")
    print("=" * 70)
    print()
    print("1. Open http://localhost:5000 in your browser")
    print("2. Upload a video file OR paste a direct URL")
    print("3. Enable detection options (Cars/Airplanes)")
    print("4. Click 'Extract Frames' to process")
    print("5. Download extracted frames or view results")
    print()
    
    # Create test documentation
    test_guide = APP_DIR / "TESTING_GUIDE.md"
    
    guide_content = """# 🎬 YOLO Frame Extraction Testing Guide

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

"""
    
    with open(test_guide, 'w') as f:
        f.write(guide_content)
    
    print(f"✅ Testing guide saved to: {test_guide}")
    print()
    print("System is ready! Upload your video or paste a URL to start testing.")

if __name__ == "__main__":
    main()
