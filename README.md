# Video Frame Extractor

Web app that saves the frames of a video in which YOLOv8 detects cars or airplanes.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Open http://127.0.0.1:5000. The model (`models/yolov8n.pt`) downloads on first use.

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
- Frames are kept in `outputs/<job id>/`. They are never deleted automatically.
- Uploaded videos are deleted after processing.
- Processing happens during the request, so long videos take a while.

Environment variables: `HOST`, `PORT`, `APP_PASSWORD`, `DATA_DIR`, `YOLO_MODEL_PATH`.

## API

- `POST /upload` (form: `video`, `classes`, `format`, `quality`)
- `POST /process-url` (JSON: `url`, `classes`, `format`, `quality`)
- `GET /outputs/<job id>/<file>`
- `GET /download-all/<job id>` (zip)
- `GET /health`

`classes` is `car`, `airplane` or `car,airplane`.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -t .
```
