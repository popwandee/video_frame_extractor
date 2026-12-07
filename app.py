"""
Video Frame Extractor: saves the frames of a video in which YOLOv8 detects
cars or airplanes.
"""

import hmac
import io
import os
import re
import shutil
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import cv2
from flask import Flask, abort, jsonify, render_template, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

from fetch import FetchError, download

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_EXTENSIONS = {"mp4", "avi", "mov", "mkv", "webm", "flv", "m4v", "wmv", "jpg", "jpeg", "png"}
CLASSES = {"car": 2, "airplane": 4}  # COCO class indices
JOB_ID = re.compile(r"[0-9a-f]{32}")
FRAME_NAME = re.compile(r"frame_\d{6,}\.(png|jpg)")
MAX_BYTES = 500 * 1024 * 1024

app = Flask(__name__)
app.config.update(
    MAX_CONTENT_LENGTH=MAX_BYTES,
    DATA_DIR=Path(os.environ.get("DATA_DIR", BASE_DIR)),
    MODEL_PATH=os.environ.get("YOLO_MODEL_PATH", str(BASE_DIR / "models" / "yolov8n.pt")),
    PASSWORD=os.environ.get("APP_PASSWORD", ""),
    FRAME_STEP=10,      # analyse every Nth frame
    MAX_FRAMES=300,     # most frames saved per video
    MIN_CONFIDENCE=0.25,
    PREVIEW_TTL=60 * int(os.environ.get("PREVIEW_TTL_MINUTES", "60")),
)

_model = None
_model_lock = threading.Lock()  # one inference at a time
_active_jobs = set()            # being processed, so never expired
_files_lock = threading.Lock()  # guards keeping, discarding and expiry


def get_model():
    global _model
    if _model is None:
        from ultralytics import YOLO

        Path(app.config["MODEL_PATH"]).parent.mkdir(parents=True, exist_ok=True)
        _model = YOLO(app.config["MODEL_PATH"])  # downloads the weights if missing
    return _model


def upload_dir():
    path = app.config["DATA_DIR"] / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def job_dir(area, job_id):
    """Folder of one job: temporary "previews" or kept "outputs"."""
    if not JOB_ID.fullmatch(job_id):
        abort(404)
    return app.config["DATA_DIR"] / area / job_id


def remove_expired():
    """Delete previews and leftover uploads that nobody came back for."""
    limit = time.time() - app.config["PREVIEW_TTL"]
    with _files_lock:
        for area in ("previews", "uploads"):
            for path in (app.config["DATA_DIR"] / area).glob("*"):
                if path.name in _active_jobs or path.stat().st_mtime > limit:
                    continue
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink(missing_ok=True)


def start_cleanup():
    def loop():
        while True:
            try:
                remove_expired()
            except OSError as e:
                app.logger.warning("cleanup failed: %s", e)
            time.sleep(min(300, app.config["PREVIEW_TTL"]))

    threading.Thread(target=loop, daemon=True).start()


def extension(filename):
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def parse_options(data):
    """Validate the settings shared by uploads and URLs."""
    names = data.get("classes", ",".join(CLASSES))
    names = [n for n in str(names).split(",") if n]
    if not names or any(n not in CLASSES for n in names):
        abort(400, "Choose cars, airplanes or both.")
    output_format = data.get("format", "png")
    if output_format not in ("png", "jpeg"):
        abort(400, "Format must be png or jpeg.")
    try:
        quality = int(data.get("quality", 85))
    except (TypeError, ValueError):
        abort(400, "Quality must be a number.")
    return {"classes": [CLASSES[n] for n in names], "format": output_format,
            "quality": min(max(quality, 1), 100)}


def process_video(path, options):
    """Detect objects in the video at path and save matching frames."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        abort(400, "Could not read this file as a video or image.")

    remove_expired()
    job_id = uuid.uuid4().hex
    out_dir = job_dir("previews", job_id)
    _active_jobs.add(job_id)
    out_dir.mkdir(parents=True)
    suffix = "jpg" if options["format"] == "jpeg" else "png"
    params = [cv2.IMWRITE_JPEG_QUALITY, options["quality"]] if suffix == "jpg" else []
    fps = cap.get(cv2.CAP_PROP_FPS)
    names = {index: name for name, index in CLASSES.items()}
    frames, number, read_any, truncated = [], 0, False, False

    try:
        while cap.grab():
            number += 1
            if (number - 1) % app.config["FRAME_STEP"]:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                continue
            read_any = True
            with _model_lock:
                result = get_model()(frame, verbose=False, classes=options["classes"],
                                     conf=app.config["MIN_CONFIDENCE"])[0]
            if not len(result.boxes):
                continue
            if len(frames) >= app.config["MAX_FRAMES"]:
                truncated = True
                break
            filename = f"frame_{number:06d}.{suffix}"
            if not cv2.imwrite(str(out_dir / filename), frame, params):
                raise OSError(f"could not write {filename}")
            frames.append({
                "frame_number": number,
                "timestamp": (number - 1) / fps if fps > 0 else 0,
                "name": filename,
                "url": f"/previews/{job_id}/{filename}",
                "detected_classes": sorted({names[int(c)] for c in result.boxes.cls}),
                "box_count": len(result.boxes),
            })
    except BaseException:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    finally:
        cap.release()
        _active_jobs.discard(job_id)

    if not frames:
        out_dir.rmdir()
    else:
        os.utime(out_dir)  # the preview period starts now

    if not read_any:
        abort(400, "Could not read this file as a video or image.")
    return {"success": True, "job_id": job_id, "results_count": len(frames),
            "truncated": truncated, "results": frames,
            "expires_in_minutes": app.config["PREVIEW_TTL"] // 60}


def process_and_remove(path, options):
    try:
        return jsonify(process_video(path, options))
    finally:
        path.unlink(missing_ok=True)


@app.before_request
def protect():
    password = app.config["PASSWORD"]
    if password:
        auth = request.authorization
        if not auth or not hmac.compare_digest((auth.password or "").encode(), password.encode()):
            return "Authentication required", 401, {"WWW-Authenticate": 'Basic realm="frames"'}
    # stop other websites from posting to this app through the user's browser
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
        abort(403, "Cross-site request refused.")


@app.errorhandler(HTTPException)
def json_error(error):
    return jsonify({"error": error.description}), error.code


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload_video():
    file = request.files.get("video")
    if not file or not file.filename:
        abort(400, "No video file provided.")
    ext = extension(file.filename)
    if ext not in ALLOWED_EXTENSIONS:
        abort(400, "File type not allowed.")
    options = parse_options(request.form)
    stem = secure_filename(file.filename.rsplit(".", 1)[0])[:50]
    path = upload_dir() / f"{uuid.uuid4().hex}_{stem}.{ext}"
    file.save(path)
    return process_and_remove(path, options)


@app.route("/process-url", methods=["POST"])
def process_url():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data.get("url"):
        abort(400, "No URL provided.")
    options = parse_options(data)
    url = str(data["url"])
    ext = extension(urlsplit(url).path)
    path = upload_dir() / f"{uuid.uuid4().hex}.{ext if ext in ALLOWED_EXTENSIONS else 'mp4'}"
    try:
        download(url, path, MAX_BYTES)
    except FetchError as e:
        abort(400, str(e))
    return process_and_remove(path, options)


@app.route("/previews/<job_id>/<filename>")
def preview_file(job_id, filename):
    return send_from_directory(job_dir("previews", job_id), filename)


@app.route("/jobs/<job_id>/keep", methods=["POST"])
def keep_frames(job_id):
    """Keep the selected frames and erase all other previews of this job."""
    data = request.get_json(silent=True)
    names = data.get("files") if isinstance(data, dict) else None
    if not isinstance(names, list) or not names or not all(
            isinstance(n, str) and FRAME_NAME.fullmatch(n) for n in names):
        abort(400, "Select at least one frame.")
    preview, kept = job_dir("previews", job_id), job_dir("outputs", job_id)
    with _files_lock:
        if not preview.is_dir():
            abort(404, "This preview has expired or was already saved.")
        # check everything before changing anything
        if not all((preview / n).is_file() for n in names):
            abort(400, "A selected frame no longer exists.")
        kept.mkdir(parents=True, exist_ok=True)
        for name in set(names):
            (preview / name).replace(kept / name)
        shutil.rmtree(preview)
    return jsonify({"success": True, "kept": len(set(names)),
                    "download_url": f"/download-all/{job_id}"})


@app.route("/jobs/<job_id>/discard", methods=["POST"])
def discard_frames(job_id):
    with _files_lock:
        shutil.rmtree(job_dir("previews", job_id), ignore_errors=True)
    return jsonify({"success": True})


@app.route("/download-all/<job_id>")
def download_all_frames(job_id):
    directory = job_dir("outputs", job_id)
    files = sorted(directory.glob("frame_*")) if directory.is_dir() else []
    if not files:
        abort(404, "No frames found for this video.")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as zf:  # images are compressed already
        for path in files:
            zf.write(path, path.name)
    archive.seek(0)
    return send_file(archive, mimetype="application/zip", as_attachment=True,
                     download_name=f"frames_{job_id[:8]}.zip")


@app.route("/health")
def health_check():
    return jsonify({"status": "healthy", "model_downloaded": Path(app.config["MODEL_PATH"]).exists()})


def main():
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    if host not in ("127.0.0.1", "localhost", "::1") and not app.config["PASSWORD"]:
        sys.exit("Set APP_PASSWORD before listening on a network address.")
    start_cleanup()
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
