# Video Frame Extractor

Web app that finds cars, airplanes or license plates in a video (or image) and saves the best
frame of each object. Cars and airplanes are found with YOLOv8; license plates need a separate
plate model (see below).

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Open http://127.0.0.1:5000. The COCO model (`models/yolov8n.pt`) downloads on first use.

### License plate model

Plate detection needs a YOLO license plate model, which is not bundled. Put its weights at
`models/license_plate.pt` (or set `PLATE_MODEL_PATH`). Without the file the app answers with an
error asking for it. `models/` is git-ignored. A model that works:
`alpr-yolo11s-aug.pt` from https://github.com/NeuralNet-Hub/assets/releases/download/v0.0.1/alpr-yolo11s-aug.pt
(saved as `models/license_plate.pt`).

## Using the app

Tabs: **Home**, **Video URL**, **Results**, **Saved**, **Settings** (plus **Logout** when a password is set).

1. **Home:** choose the detection method, then upload a file.
   - **Cars and Airplanes**: tick Cars, Airplanes or both.
   - **License plates**
2. **Video URL:** the same with a direct http(s) file link (private network addresses are refused).
3. **Results:** review the frames found. Similar frames close in time are grouped and the best of each
   group is pre-selected. **Download selected** keeps your choice in `outputs/` as a zip and erases
   the rest; **Discard all** erases everything.
4. **Saved:** pick a category (License plates, or Cars and Airplanes), then a batch (date, time, source,
   what was found, number of frames, size), then view its images. Frames can be downloaded or deleted.
5. **Settings:** change the password; output format (PNG/JPEG) and JPEG quality.

Detection choices are remembered in the browser.

## How it works

- Every 10th frame is analysed (`FRAME_STEP`); at most 300 frames are saved per video (`MAX_FRAMES`).
  Detections need 25% confidence (`MIN_CONFIDENCE`).
- **Tracking:** each car, airplane or plate is followed from one analysed frame to the next (same
  class, similar size, nearby; unseen for more than 2 analysed frames ends the track) and only its
  best frame is kept, so an object standing in view does not fill the results with copies.
  Tuning: `TrackSelector.MAX_MISSED`, `MAX_SHIFT`, `MAX_RESIZE`.
- **Best frame** = highest `sharpness x detector confidence`, measured on the object's crop scaled to a
  fixed width (`PLATE_CROP_WIDTH`, `OBJECT_CROP_WIDTH`).
  - Objects cut by the picture edge score lower: a plate counts half; a car or airplane 60% when
    cut by one edge, 40% by more.
  - For an airplane the sharpest end (a quarter of its length) counts as much as the whole, to favour
    a clear tail with its registration number.
  - This is an estimate: there is no tail detector and no OCR, so the text itself is never read.
- **Saved frames** are full frames with boxes and track numbers: green for cars (and for the vehicles
  around plates), blue for airplanes, red for plates. Plate boxes sit a little outside the plate so
  the text stays readable. The card shows the track numbers and a 0-100 clarity (against the best
  object of that class in the video).
- Frames that look alike and are close in time (within 2 s, at most 15 s per group) form a group; the
  best (clearest, then most detections, then sharpest) is pre-selected.
  Tuning: `GROUP_MAX_DIFF`, `GROUP_MAX_GAP`, `GROUP_MAX_SPAN`.
- Processing happens during the request, so long videos take a while. Uploaded videos are deleted
  afterwards.

### Where files go

| Method | Review (temporary) | Kept |
|---|---|---|
| Cars and Airplanes | `previews/<job id>/` | `outputs/<job id>/` |
| License plates | `plate_previews/<job id>/` | `plate_outputs/<job id>/` |

Previews you do not act on are erased after 60 minutes (`PREVIEW_TTL_MINUTES`). Kept frames are never
deleted automatically; delete them in the Saved tab.

## Access from other machines

By default only the local machine can connect. To listen on the network, set a password; the app
refuses to start without one.

```bash
cp .env.example .env && chmod 600 .env   # set APP_PASSWORD
bash boot_start.sh
```

Browsers sign in on a login page; scripts such as curl may send the password with HTTP basic auth
(any user name). The password can be changed in Settings and then replaces `APP_PASSWORD`. The
connection is plain HTTP, so use a trusted network or put an HTTPS proxy in front.

Environment variables: `HOST`, `PORT`, `APP_PASSWORD`, `SECRET_KEY`, `DATA_DIR`, `YOLO_MODEL_PATH`,
`PLATE_MODEL_PATH`, `PREVIEW_TTL_MINUTES`.

## Deployment (CI/CD)

`.github/workflows/python-ci.yml` runs the tests on every push and pull request. On a push to `main`,
after the tests pass, the `deploy` job runs on the self-hosted runner `imagery-cmig`: it pulls `main`
into `~/video_frame_extractor` and runs `update_project.sh` (install requirements, syntax check, tests,
restart, health check). Model files in `models/` stay on the server.

## API

- `POST /upload` (form: `video`, `method`, `classes`, `format`, `quality`)
- `POST /process-url` (JSON: `url`, `method`, `classes`, `format`, `quality`)
- `GET /previews/<job id>/<file>`
- `POST /jobs/<job id>/keep` (JSON: `files`, a list of frame names)
- `POST /jobs/<job id>/discard`
- `GET /library` (saved batches with their frames)
- `GET /outputs/<job id>/<file>`
- `POST /library/<job id>/delete` (JSON: `files`, or `all`: true)
- `GET /download-all/<job id>` (zip of kept frames)
- `POST /settings/password` (JSON: `current`, `new`)
- `GET /health`

`method` is `objects` (default) or `plate`. For `objects`, `classes` is `car`, `airplane` or
`car,airplane`; for `plate` it is ignored.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

The tests replace the YOLO models with fakes, so they need neither weights nor a GPU.
