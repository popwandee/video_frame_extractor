# Video Frame Extractor

Web app that saves the frames of a video in which YOLOv8 detects cars or airplanes, or in which a
license plate model finds license plates.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Open http://127.0.0.1:5000. The model (`models/yolov8n.pt`) downloads on first use.

## License plate detection

On the **Home** tab choose the detection method before uploading: **Cars and Airplanes** (tick one or both)
or **License plates**. Plate detection needs a YOLO license plate model, which is not bundled:
put its weights at `models/license_plate.pt` (or set `PLATE_MODEL_PATH`). Without it the app
answers with an error asking for the file.

- Frames with at least one plate are saved as the **full frame** with a red box around each plate
  and a green box around each car, bus or truck (`yolov8n.pt` finds the vehicles).
- Each plate is **tracked** from one analysed frame to the next (nearest plate of similar size;
  a plate missing for more than 2 analysed frames ends its track). Only the clearest frame of
  each plate is kept, so a car standing in view no longer fills the results with copies.
  Clearest = sharpest plate crop (scaled to a fixed width) times detector confidence; plates cut
  off by the picture edge count half. The card shows the plate number (`#1`) and its clarity (0-100
  against the best plate of the video). Tuning: `PLATE_CROP_WIDTH`, `PlateSelector.MAX_MISSED`,
  `MAX_SHIFT`. This is a sharpness estimate, not OCR; the text itself is not read.
- Plate results are kept apart from car/airplane results: `plate_previews/<job id>/` while
  reviewing and `plate_outputs/<job id>/` once kept. The Saved tab lists them in their own section.

## Access from other machines

By default only the local machine can connect. To listen on the network, set a
password; the app refuses to start without one.

```bash
cp .env.example .env && chmod 600 .env   # set APP_PASSWORD
bash boot_start.sh
```

The browser asks for a login: any user name, with that password. The connection
is plain HTTP, so use a trusted network or put an HTTPS proxy in front.

## Behaviour

- Uploads video or JPG/PNG files, or a direct http(s) file URL, up to 500 MB.
- URLs that point to local or private network addresses are refused.
- Every 10th frame is analysed; at most 300 frames are saved per video.
- **Tracking (all methods):** each car, airplane or plate is followed from one analysed frame to the
  next (same class, similar size, nearby; unseen for more than 2 analysed frames ends the track) and
  only its best frame is kept. Best for a car = whole in the picture, sharp, large; for an airplane the
  same, and the sharpest end (a quarter of its length) counts as much as the whole, to favour a clear
  tail with its registration number. There is no tail detector or OCR, so this is an estimate.
  Frames cut by the picture edge score lower (an airplane cut by one edge counts 60%, by more 40%).
  Saved frames are full frames with a box and track number around every car (green) and
  airplane (blue). The result card shows the track numbers and a 0-100 clarity. Tuning: `OBJECT_CROP_WIDTH`,
  `TrackSelector.MAX_MISSED`, `MAX_SHIFT`.
- Frames that look alike and are close in time (within 2 s, at most 15 s per group) are shown as one
  group. The best frame of each group (most detections, then sharpest) is pre-selected; use
  **Keep best only** per group or **Best of each group** to reset the choice.
  Tuning: `GROUP_MAX_DIFF`, `GROUP_MAX_GAP`, `GROUP_MAX_SPAN` in `app.config`.
- Found frames go to a temporary folder, `previews/<job id>/`, for you to review.
- **Download selected** moves your choice to `outputs/<job id>/`, downloads it as
  a zip and erases the other frames. **Discard all** erases everything.
- Previews you do not act on are erased after 60 minutes (`PREVIEW_TTL_MINUTES`).
- Kept frames in `outputs/` are never deleted automatically.
- Uploaded videos are deleted after processing.
- Processing happens during the request, so long videos take a while.

Environment variables: `HOST`, `PORT`, `APP_PASSWORD`, `DATA_DIR`, `YOLO_MODEL_PATH`, `PLATE_MODEL_PATH`, `PREVIEW_TTL_MINUTES`.

## API

- `POST /upload` (form: `video`, `method`, `classes`, `format`, `quality`)
- `POST /process-url` (JSON: `url`, `method`, `classes`, `format`, `quality`)
- `GET /previews/<job id>/<file>`
- `POST /jobs/<job id>/keep` (JSON: `files`, a list of frame names)
- `POST /jobs/<job id>/discard`
- `GET /download-all/<job id>` (zip of kept frames)
- `GET /health`

`classes` is `car`, `airplane` or `car,airplane`. `method` is `objects` (default) or `plate`;
with `plate`, `classes` is ignored.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -t .
```
