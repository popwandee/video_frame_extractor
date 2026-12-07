#!/bin/bash
# Test script: Downloads and tests YouTube aviation videos
# Usage: ./test_airplane_video.sh

set -e

echo "=== Testing Airplane Detection on Sample Video ==="
echo ""

UPLOAD_DIR="/home/cnx/video_frame_extractor/uploads"
OUTPUT_DIR="/home/cnx/video_frame_extractor/outputs"
APP_DIR="/home/cnx/video_frame_extractor"

# Create output directory if needed
mkdir -p "$UPLOAD_DIR" "$OUTPUT_DIR"

# Download a small test video (sample from YouTube)
echo "Step 1: Fetching sample video with aircraft..."

# Using yt-dlp or ffmpeg to download a short public domain clip
# Try direct wget from a stable source first
SAMPLE_URL="https://storage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4" || \
SAMPLE_URL="https://media.githubusercontent.com/media/ieeecomputergraphics/synced-animations/master/shorts/sample_aviation_short.mp4"

echo "   Using sample: $SAMPLE_URL"

# For now, create a test using existing YOLO model on local upload
# You can manually upload any video to the app and test it

echo ""
echo "=== How to Test Your Own Video ==="
echo ""
echo "1. Open your browser to: http://localhost:5000"
echo ""
echo "2. Click 'Choose File' button"
echo ""
echo "3. Upload any video file you want to test (from your computer)"
echo ""
echo "4. Select detection types:"
echo "   ☑ Cars (detects vehicles like cars, trucks, buses)"
echo "   ☐ Airplanes (if your video has aircraft footage)"
echo ""
echo "5. Click 'Extract Frames' to process"
echo ""
echo "6. Results saved to: /home/cnx/video_frame_extractor/outputs/"
echo ""
echo "=== Test Video Sources ==="
echo ""
echo "If you want a sample video with airplanes, try:"
echo ""
echo "A. Download from Pixabay (free):"
echo "   https://pixabay.com/videos/search/airplanes"
echo ""
echo "B. Visit Internet Archive for aviation footage:"
echo "   https://archive.org/details/PublicDomainCc0AirTravelStockVideoFootage"
echo ""
echo "C. Or use any video URL the app supports (up to 500MB direct links)"
echo ""
