"""
Video Frame Extractor: saves the frames of a video in which YOLOv8 detects
cars or airplanes, or in which a license plate model finds license plates.
"""

import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import cv2
from flask import (Flask, abort, jsonify, redirect, render_template, request, send_file,
                   send_from_directory, session)
from flask.sessions import SecureCookieSessionInterface
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from fetch import FetchError, download

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_EXTENSIONS = {"mp4", "avi", "mov", "mkv", "webm", "flv", "m4v", "wmv", "jpg", "jpeg", "png"}
CLASSES = {"car": 2, "airplane": 4}  # COCO class indices
VEHICLE_CLASSES = [2, 5, 7]          # COCO car, bus, truck: drawn around plates
METHODS = ("objects", "plate")
# Results of each method live in their own folders.
AREAS = {"objects": {"previews": "previews", "outputs": "outputs"},
         "plate": {"previews": "plate_previews", "outputs": "plate_outputs"}}
META_KEYS = ("frame_number", "timestamp", "detected_classes", "group", "track_ids", "clarity")
PLATE_COLOR, VEHICLE_COLOR = (0, 0, 255), (0, 200, 0)  # BGR: red plate, green vehicle
AIRPLANE_COLOR = (255, 120, 0)                          # BGR: blue airplane
JOB_ID = re.compile(r"[0-9a-f]{32}")
FRAME_NAME = re.compile(r"frame_\d{6,}\.(png|jpg)")
MAX_BYTES = 500 * 1024 * 1024
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

app = Flask(__name__)
app.config.update(
    MAX_CONTENT_LENGTH=MAX_BYTES,
    DATA_DIR=Path(os.environ.get("DATA_DIR", BASE_DIR)),
    MODEL_PATH=os.environ.get("YOLO_MODEL_PATH", str(BASE_DIR / "models" / "yolov8n.pt")),
    PLATE_MODEL_PATH=os.environ.get("PLATE_MODEL_PATH", str(BASE_DIR / "models" / "license_plate.pt")),
    PASSWORD=os.environ.get("APP_PASSWORD", ""),
    FRAME_STEP=10,      # analyse every Nth frame
    MAX_FRAMES=300,     # most frames saved per video
    MIN_CONFIDENCE=0.25,
    PLATE_CROP_WIDTH=160,  # plate crops are scaled to this width before judging sharpness
    OBJECT_CROP_WIDTH=320, # the same for cars and airplanes
    GROUP_MAX_DIFF=0.06,   # frames differing less than this (0..1) look alike
    GROUP_MAX_GAP=2.0,     # seconds between neighbours of one group
    GROUP_MAX_SPAN=15.0,   # longest stretch of video one group may cover
    SESSION_COOKIE_NAME="vfe_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=7 * 24 * 3600,
    PREVIEW_TTL=60 * int(os.environ.get("PREVIEW_TTL_MINUTES", "60")),
)

_model = None
_plate_model = None
_model_lock = threading.Lock()  # one inference at a time
_active_jobs = set()            # being processed, so never expired
_files_lock = threading.Lock()  # guards keeping, discarding and expiry
_password_lock = threading.Lock()
_verified = set()               # (stored hash, sha256 of password) already checked, to stay fast


def get_model():
    global _model
    if _model is None:
        from ultralytics import YOLO

        Path(app.config["MODEL_PATH"]).parent.mkdir(parents=True, exist_ok=True)
        _model = YOLO(app.config["MODEL_PATH"])  # downloads the weights if missing
    return _model


def get_plate_model():
    """License plate detector. Its weights must be supplied (PLATE_MODEL_PATH)."""
    global _plate_model
    if _plate_model is None:
        path = Path(app.config["PLATE_MODEL_PATH"])
        if not path.is_file():
            abort(400, f"License plate model not found. Put YOLO license plate weights at {path} "
                       "or set PLATE_MODEL_PATH.")
        from ultralytics import YOLO

        _plate_model = YOLO(str(path))
    return _plate_model


def upload_dir():
    path = app.config["DATA_DIR"] / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def job_dir(area, job_id, method=None):
    """Folder of one job: temporary "previews" or kept "outputs".

    Without a method the job is looked up in every method's folders.
    """
    if not JOB_ID.fullmatch(job_id):
        abort(404)
    if method is None:
        method = job_method(area, job_id)
    return app.config["DATA_DIR"] / AREAS[method][area] / job_id


def job_method(area, job_id):
    """Method of an existing job, found by where its folder is; "objects" if none."""
    for method in METHODS:
        if (app.config["DATA_DIR"] / AREAS[method][area] / job_id).is_dir():
            return method
    return "objects"


def remove_expired():
    """Delete previews and leftover uploads that nobody came back for."""
    limit = time.time() - app.config["PREVIEW_TTL"]
    with _files_lock:
        areas = ["uploads"] + [AREAS[m]["previews"] for m in METHODS]
        for area in areas:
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


def password_file():
    return app.config["DATA_DIR"] / "password.json"


def stored_hash():
    """Hash of a password changed in the web app; it replaces APP_PASSWORD."""
    try:
        return json.loads(password_file().read_text(encoding="utf-8"))["hash"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def password_required():
    return bool(stored_hash() or app.config["PASSWORD"])


def password_matches(candidate):
    stored = stored_hash()
    if not stored:
        return hmac.compare_digest(candidate.encode(), app.config["PASSWORD"].encode())
    key = (stored, hashlib.sha256(candidate.encode()).hexdigest())
    if key in _verified:
        return True
    if check_password_hash(stored, candidate):
        _verified.add(key)
        return True
    return False


def auth_stamp():
    """Changes whenever the password changes, which ends every older login."""
    return hashlib.sha256((stored_hash() or app.config["PASSWORD"]).encode()).hexdigest()[:32]


def secret_key():
    """Key that signs login cookies: SECRET_KEY, or one generated and kept in DATA_DIR."""
    configured = os.environ.get("SECRET_KEY")
    if configured:
        return configured
    path = app.config["DATA_DIR"] / "secret_key"
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32)
    path.write_text(key, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return key


class LazyKeySessions(SecureCookieSessionInterface):
    """Loads the signing key when the first request needs it, not at import time."""

    def open_session(self, app, request):
        if not app.secret_key:
            app.secret_key = secret_key()
        return super().open_session(app, request)


app.session_interface = LazyKeySessions()


def logged_in():
    return session.get("stamp") == auth_stamp()


def save_password(new):
    path = password_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"hash": generate_password_hash(new)}), encoding="utf-8")
    try:
        temp.chmod(0o600)
    except OSError:
        pass
    temp.replace(path)
    _verified.clear()


def read_meta(directory):
    try:
        data = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_meta(directory, data):
    (directory / "meta.json").write_text(json.dumps(data), encoding="utf-8")


def extension(filename):
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def parse_options(data):
    """Validate the settings shared by uploads and URLs."""
    method = data.get("method", "objects")
    if method not in METHODS:
        abort(400, "Method must be objects or plate.")
    names = data.get("classes", ",".join(CLASSES))
    names = [n for n in str(names).split(",") if n]
    if method == "plate":
        names = []
    elif not names or any(n not in CLASSES for n in names):
        abort(400, "Choose cars, airplanes or both.")
    output_format = data.get("format", "png")
    if output_format not in ("png", "jpeg"):
        abort(400, "Format must be png or jpeg.")
    try:
        quality = int(data.get("quality", 85))
    except (TypeError, ValueError):
        abort(400, "Quality must be a number.")
    return {"method": method, "classes": [CLASSES[n] for n in names], "format": output_format,
            "quality": min(max(quality, 1), 100)}


def signature(frame):
    """Tiny grayscale picture and sharpness score used to compare frames."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (32, 24), interpolation=cv2.INTER_AREA).astype("float32") / 255
    return small, float(cv2.Laplacian(gray, cv2.CV_64F).var())


def group_frames(frames, signatures, fps):
    """Group saved frames that look alike and are close in time.

    frames: dicts in video order with "frame_number" and "box_count".
    signatures: matching (thumbnail, sharpness) pairs from signature().
    Returns lists of indexes into frames; each list is one group. A frame joins
    the current group when it is near the previous frame in time, differs little
    from it, and the group does not span too long a stretch of video.
    """
    rate = fps if fps > 0 else 30.0
    max_diff, max_gap = app.config["GROUP_MAX_DIFF"], app.config["GROUP_MAX_GAP"]
    max_span = app.config["GROUP_MAX_SPAN"]
    groups = []
    for i, frame in enumerate(frames):
        if groups:
            current = groups[-1]
            prev, first = frames[current[-1]], frames[current[0]]
            near = (frame["frame_number"] - prev["frame_number"]) / rate <= max_gap
            short = (frame["frame_number"] - first["frame_number"]) / rate <= max_span
            alike = float(abs(signatures[i][0] - signatures[current[-1]][0]).mean()) <= max_diff
            if near and short and alike:
                current.append(i)
                continue
        groups.append([i])
    return groups


def describe_groups(frames, signatures, fps):
    """Add a group number to every frame and return the groups with their best frame."""
    result = []
    for number, members in enumerate(group_frames(frames, signatures, fps), start=1):
        # best = clearest plate (plate method), then most detections, then sharpest
        best = max(members, key=lambda i: (frames[i].get("quality", 0), frames[i]["box_count"],
                                           signatures[i][1]))
        for i in members:
            frames[i]["group"] = number
        result.append({"id": number, "best": frames[best]["name"],
                       "frames": [frames[i]["name"] for i in members],
                       "start": frames[members[0]]["timestamp"],
                       "end": frames[members[-1]]["timestamp"]})
    return result


def detections(result):
    """(x1, y1, x2, y2, confidence, class index) for each box of a YOLO result."""
    boxes = result.boxes
    return [(*[float(v) for v in xyxy], float(conf), int(cls))
            for xyxy, conf, cls in zip(boxes.xyxy, boxes.conf, boxes.cls)]


def draw_boxes(frame, items, color, label, gap=0.0, tags=None):
    """Draw a box and caption per item. gap (share of the box's short side) keeps the
    line and the caption off the object, so a plate stays readable inside its box."""
    height, width = frame.shape[:2]
    thickness = max(2, round(max(height, width) / 500))
    scale = max(0.5, max(height, width) / 1600)
    for n, (x1, y1, x2, y2, conf, _) in enumerate(items):
        pad = round(thickness + (max(3, gap * min(x2 - x1, y2 - y1)) if gap else 0))
        left, top = max(int(x1) - pad, 0), max(int(y1) - pad, 0)
        right, bottom = min(int(x2) + pad, width - 1), min(int(y2) + pad, height - 1)
        cv2.rectangle(frame, (left, top), (right, bottom), color, thickness)
        text = f"{label}{tags[n] if tags else ''} {conf:.2f}"
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
        box_h = th + base
        # caption above the box, or below it when there is no room; never over the object
        y = top - box_h if top - box_h >= 0 else min(bottom + 1, height - box_h)
        if not gap and y < 0:
            y = 0
        cv2.rectangle(frame, (left, y), (left + tw, y + box_h), color, -1)
        cv2.putText(frame, text, (left, y + th), cv2.FONT_HERSHEY_SIMPLEX, scale,
                    (255, 255, 255), 1, cv2.LINE_AA)


def crop_gray(frame, box, width):
    """Grayscale crop of box scaled to a fixed width, and whether the picture edge cuts it.

    Scaling first means a blurry enlarged crop scores low and a crisp large one scores high.
    Returns (None, False) for a crop too small to judge.
    """
    height, full = frame.shape[:2]
    x1, y1 = max(int(box[0]), 0), max(int(box[1]), 0)
    x2, y2 = min(int(box[2]), full), min(int(box[3]), height)
    if x2 - x1 < 4 or y2 - y1 < 4:
        return None, False
    gray = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
    rows = max(1, round(gray.shape[0] * width / gray.shape[1]))
    gray = cv2.resize(gray, (width, rows),
                      interpolation=cv2.INTER_AREA if gray.shape[1] > width else cv2.INTER_LINEAR)
    margin = 2
    clipped = x1 <= margin or y1 <= margin or x2 >= full - margin or y2 >= height - margin
    return gray, clipped


def sharpness(gray):
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def edge_count(frame, box, margin=2):
    height, width = frame.shape[:2]
    return sum((box[0] <= margin, box[1] <= margin, box[2] >= width - margin,
                box[3] >= height - margin))


def plate_quality(frame, item):
    """How readable a plate probably is: sharpness of its crop times detector confidence.
    A plate cut off by the picture edge counts half."""
    gray, clipped = crop_gray(frame, item[:4], app.config["PLATE_CROP_WIDTH"])
    if gray is None:
        return 0.0
    return sharpness(gray) * item[4] * (0.5 if clipped else 1.0)


def object_quality(frame, item):
    """How well a car or airplane is shown: the whole object inside the picture, sharp, and
    large. For an airplane the sharpest end (a quarter of its length) counts as much as the
    whole, since the tail with its registration number is what has to be legible. There is
    no tail detector, so this is an estimate."""
    gray, _ = crop_gray(frame, item[:4], app.config["OBJECT_CROP_WIDTH"])
    if gray is None:
        return 0.0
    score = sharpness(gray)
    if item[5] == CLASSES["airplane"]:
        end = max(gray.shape[1] // 4, 4)
        score = 0.5 * score + 0.5 * max(sharpness(gray[:, :end]), sharpness(gray[:, -end:]))
    whole = {0: 1.0, 1: 0.6}.get(edge_count(frame, item[:4]), 0.4)  # cut by 0, 1 or more edges
    return score * item[4] * whole


class TrackSelector:
    """Follows each object from one analysed frame to the next and keeps its best frame.

    An object is matched to the nearest object of the same class seen in the previous analysed
    frames (similar size, moved less than a few widths); one unseen for more than MAX_MISSED
    analysed frames ends its track. Each track owns the one saved frame in which it scored best.
    """

    MAX_MISSED = 2
    MAX_SHIFT = 3.0   # in object widths
    MAX_RESIZE = 3.0  # object width may change by this factor between analysed frames

    def __init__(self):
        self.tracks = {}   # id -> {"box", "seen", "quality", "name"}
        self.owners = {}   # saved frame name -> ids of the tracks it is the best frame of
        self.step = 0
        self.next_id = 1

    def match(self, items):
        """Track id for each (x1, y1, x2, y2, conf, class) item; new objects start new tracks."""
        boxes = [item[:4] for item in items]
        self.step += 1
        pairs = []
        for tid, track in self.tracks.items():
            if self.step - track["seen"] > self.MAX_MISSED + 1:
                continue
            tx1, ty1, tx2, ty2 = track["box"]
            tw = max(tx2 - tx1, 1.0)
            for j, (x1, y1, x2, y2) in enumerate(boxes):
                if items[j][5] != track["cls"]:
                    continue
                w = max(x2 - x1, 1.0)
                if not 1 / self.MAX_RESIZE <= w / tw <= self.MAX_RESIZE:
                    continue
                shift = ((x1 + x2 - tx1 - tx2) ** 2 + (y1 + y2 - ty1 - ty2) ** 2) ** 0.5 / 2
                if shift / max(w, tw) <= self.MAX_SHIFT:
                    pairs.append((shift / max(w, tw), tid, j))
        ids, used = [None] * len(boxes), set()
        for _, tid, j in sorted(pairs):
            if ids[j] is None and tid not in used:
                ids[j], used = tid, used | {tid}
        for j, box in enumerate(boxes):
            if ids[j] is None:
                ids[j] = self.next_id
                self.tracks[self.next_id] = {"quality": -1.0, "name": None, "cls": items[j][5]}
                self.next_id += 1
            self.tracks[ids[j]].update(box=tuple(box), seen=self.step)
        return ids

    def observe(self, frame, items, quality):
        """Match the items of this frame; return their ids and those it improved on."""
        ids = self.match(items)
        scores = [quality(frame, item) for item in items]
        better = [(tid, q) for tid, q in zip(ids, scores) if q > self.tracks[tid]["quality"]]
        return ids, better

    def claim(self, name, better):
        """Make name the best frame of the improved tracks; return frames nobody needs now."""
        stale = []
        for tid, quality in better:
            track = self.tracks[tid]
            old = track["name"]
            track["quality"], track["name"] = quality, name
            self.owners.setdefault(name, set()).add(tid)
            if old:
                self.owners[old].discard(tid)
                if not self.owners[old]:
                    del self.owners[old]
                    stale.append(old)
        return stale


def detect_plates(frame):
    """License plates and, to draw around them, the vehicles of one frame."""
    min_conf = app.config["MIN_CONFIDENCE"]
    with _model_lock:
        plates = detections(get_plate_model()(frame, verbose=False, conf=min_conf)[0])
        if not plates:
            return [], []
        vehicles = detections(get_model()(frame, verbose=False, classes=VEHICLE_CLASSES,
                                          conf=min_conf)[0])
    return plates, vehicles


def detect_objects(frame, options):
    """Cars and/or airplanes of one frame, as detections()."""
    with _model_lock:
        result = get_model()(frame, verbose=False, classes=options["classes"],
                             conf=app.config["MIN_CONFIDENCE"])[0]
    return detections(result) if len(result.boxes) else []


def process_video(path, options, source=""):
    """Detect objects in the video at path and save matching frames."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        abort(400, "Could not read this file as a video or image.")

    remove_expired()
    job_id = uuid.uuid4().hex
    method = options["method"]
    out_dir = job_dir("previews", job_id, method)
    _active_jobs.add(job_id)
    out_dir.mkdir(parents=True)
    suffix = "jpg" if options["format"] == "jpeg" else "png"
    params = [cv2.IMWRITE_JPEG_QUALITY, options["quality"]] if suffix == "jpg" else []
    fps = cap.get(cv2.CAP_PROP_FPS)
    frames, signatures, number, read_any, truncated = [], [], 0, False, False
    selector = TrackSelector()
    names = {index: name for name, index in CLASSES.items()}

    try:
        while cap.grab():
            number += 1
            if (number - 1) % app.config["FRAME_STEP"]:
                continue
            ok, frame = cap.retrieve()
            if not ok:
                continue
            read_any = True
            if method == "plate":
                items, vehicles = detect_plates(frame)
                quality = plate_quality
            else:
                items, quality = detect_objects(frame, options), object_quality
            if not items:
                selector.observe(frame, [], quality)  # lets tracks of vanished objects age
                continue
            ids, better = selector.observe(frame, items, quality)
            if not better:
                continue  # nothing here shows its object better than a frame already saved
            if len(frames) >= app.config["MAX_FRAMES"]:
                truncated = True
                break
            if method == "plate":
                image = frame.copy()
                draw_boxes(image, vehicles, VEHICLE_COLOR, "vehicle")
                draw_boxes(image, items, PLATE_COLOR, "plate", gap=0.25,
                           tags=[f" #{tid}" for tid in ids])
                classes = ["license_plate"] + (["vehicle"] if vehicles else [])
            else:
                image = frame.copy()
                for cls, color in ((CLASSES["car"], VEHICLE_COLOR), (CLASSES["airplane"], AIRPLANE_COLOR)):
                    picked = [(item, tid) for item, tid in zip(items, ids) if item[5] == cls]
                    draw_boxes(image, [item for item, _ in picked], color, names[cls],
                               tags=[f" #{tid}" for _, tid in picked])
                classes = sorted({names[item[5]] for item in items})
            box_count = len(items)
            filename = f"frame_{number:06d}.{suffix}"
            if not cv2.imwrite(str(out_dir / filename), image, params):
                raise OSError(f"could not write {filename}")
            frames.append({
                "frame_number": number,
                "timestamp": (number - 1) / fps if fps > 0 else 0,
                "name": filename,
                "url": f"/previews/{job_id}/{filename}",
                "detected_classes": classes,
                "box_count": box_count,
            })
            signatures.append(signature(frame))
            # frames that are no object's best any more are dropped
            for old in selector.claim(filename, better):
                (out_dir / old).unlink(missing_ok=True)
                i = next(i for i, f in enumerate(frames) if f["name"] == old)
                del frames[i], signatures[i]
    except BaseException:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    finally:
        cap.release()
        _active_jobs.discard(job_id)

    best = {}  # best quality per class, to give every frame a 0-100 clarity
    for track in selector.tracks.values():
        best[track["cls"]] = max(best.get(track["cls"], 0), track["quality"])
    for f in frames:
        owned = sorted(selector.owners[f["name"]])
        f["track_ids"], f["box_count"] = owned, len(owned)
        f["quality"] = max(selector.tracks[t]["quality"] for t in owned)
        f["clarity"] = max(round(100 * selector.tracks[t]["quality"] / (best[selector.tracks[t]["cls"]] or 1))
                           for t in owned)
    groups = describe_groups(frames, signatures, fps)
    if not frames:
        out_dir.rmdir()
    else:
        write_meta(out_dir, {"source": source, "created": time.time(), "method": method, "frames": {
            f["name"]: {k: f[k] for k in META_KEYS if k in f} for f in frames}})
        os.utime(out_dir)  # the preview period starts now

    if not read_any:
        abort(400, "Could not read this file as a video or image.")
    return {"success": True, "job_id": job_id, "method": method, "results_count": len(frames),
            "truncated": truncated, "results": frames, "groups": groups,
            "expires_in_minutes": app.config["PREVIEW_TTL"] // 60}


def process_and_remove(path, options, source=""):
    try:
        return jsonify(process_video(path, options, source))
    finally:
        path.unlink(missing_ok=True)


PUBLIC_PATHS = {"/login", "/health"}


@app.before_request
def protect():
    # stop other websites from posting to this app through the user's browser
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
        abort(403, "Cross-site request refused.")
    if not password_required() or request.path in PUBLIC_PATHS or request.path.startswith("/static/"):
        return None
    auth = request.authorization  # scripts such as curl may still send the password directly
    if auth and password_matches(auth.password or ""):
        return None
    if not auth and logged_in():
        return None
    if not auth and request.method == "GET" and "text/html" in request.headers.get("Accept", ""):
        return redirect("/login")
    return jsonify({"error": "Authentication required"}), 401


@app.errorhandler(HTTPException)
def json_error(error):
    return jsonify({"error": error.description}), error.code


@app.route("/")
def index():
    return render_template("index.html", has_password=password_required(),
                           min_password=MIN_PASSWORD_LENGTH)


@app.route("/login", methods=["GET", "POST"])
def login():
    if not password_required():
        return redirect("/")
    if logged_in():
        return redirect("/")
    error = ""
    if request.method == "POST":
        candidate = request.form.get("password", "")
        if password_matches(candidate):
            session.clear()
            session.permanent = True
            session["stamp"] = auth_stamp()
            return redirect("/")
        time.sleep(1)  # slow down guessing
        error = "Wrong password."
    return render_template("login.html", error=error), 401 if error else 200


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect("/login")


@app.route("/settings/password", methods=["POST"])
def change_password():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Send the current and the new password.")
    current, new = data.get("current", ""), data.get("new", "")
    if not isinstance(current, str) or not isinstance(new, str):
        abort(400, "Passwords must be text.")
    with _password_lock:
        if password_required() and not password_matches(current):
            time.sleep(1)  # slow down guessing
            abort(403, "The current password is wrong.")
        if not MIN_PASSWORD_LENGTH <= len(new) <= MAX_PASSWORD_LENGTH:
            abort(400, f"The new password must have {MIN_PASSWORD_LENGTH} to "
                       f"{MAX_PASSWORD_LENGTH} characters.")
        if new == current:
            abort(400, "The new password must differ from the current one.")
        save_password(new)
        session["stamp"] = auth_stamp()  # keep this browser signed in; others must log in again
    return jsonify({"success": True})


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
    return process_and_remove(path, options, secure_filename(file.filename)[:120])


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
    parts = urlsplit(url)  # no query string: it can carry secrets
    return process_and_remove(path, options, f"{parts.netloc}{parts.path}"[:120])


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
    method = job_method("previews", job_id)
    preview, kept = job_dir("previews", job_id, method), job_dir("outputs", job_id, method)
    with _files_lock:
        if not preview.is_dir():
            abort(404, "This preview has expired or was already saved.")
        # check everything before changing anything
        if not all((preview / n).is_file() for n in names):
            abort(400, "A selected frame no longer exists.")
        kept.mkdir(parents=True, exist_ok=True)
        meta = read_meta(preview)
        for name in set(names):
            (preview / name).replace(kept / name)
        meta["frames"] = {n: v for n, v in meta.get("frames", {}).items() if n in set(names)}
        write_meta(kept, meta)
        shutil.rmtree(preview)
    return jsonify({"success": True, "kept": len(set(names)),
                    "download_url": f"/download-all/{job_id}"})


@app.route("/jobs/<job_id>/discard", methods=["POST"])
def discard_frames(job_id):
    with _files_lock:
        shutil.rmtree(job_dir("previews", job_id), ignore_errors=True)
    return jsonify({"success": True})


def saved_frames(directory):
    return sorted(p for p in directory.glob("frame_*") if FRAME_NAME.fullmatch(p.name))         if directory.is_dir() else []


@app.route("/library")
def library():
    """The frames kept so far, newest batch first."""
    jobs = []
    with _files_lock:
        found = [(m, d) for m in METHODS
                 for d in (app.config["DATA_DIR"] / AREAS[m]["outputs"]).glob("*")]
        for method, directory in found:
            files = saved_frames(directory)
            if not JOB_ID.fullmatch(directory.name) or not files:
                continue
            meta, details = read_meta(directory), read_meta(directory).get("frames", {})
            frames = []
            for path in files:
                info = details.get(path.name, {})
                frames.append({"name": path.name, "url": f"/outputs/{directory.name}/{path.name}",
                               "size": path.stat().st_size,
                               "frame_number": info.get("frame_number"),
                               "timestamp": info.get("timestamp"),
                               "detected_classes": info.get("detected_classes", []),
                               "track_ids": info.get("track_ids", []),
                               "clarity": info.get("clarity")})
            jobs.append({"job_id": directory.name, "method": method, "source": meta.get("source") or "Unknown source",
                         "created": meta.get("created") or directory.stat().st_mtime,
                         "count": len(frames), "size": sum(f["size"] for f in frames),
                         "frames": frames, "download_url": f"/download-all/{directory.name}"})
    jobs.sort(key=lambda job: job["created"], reverse=True)
    return jsonify({"jobs": jobs, "total_frames": sum(j["count"] for j in jobs),
                    "total_bytes": sum(j["size"] for j in jobs)})


@app.route("/outputs/<job_id>/<filename>")
def saved_file(job_id, filename):
    if not FRAME_NAME.fullmatch(filename):
        abort(404)
    return send_from_directory(job_dir("outputs", job_id), filename)


@app.route("/library/<job_id>/delete", methods=["POST"])
def delete_saved(job_id):
    """Erase chosen saved frames, or the whole batch, to free disk space."""
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    names = data.get("files")
    if not data.get("all") and (not isinstance(names, list) or not names or not all(
            isinstance(n, str) and FRAME_NAME.fullmatch(n) for n in names)):
        abort(400, "Select at least one saved frame.")
    directory = job_dir("outputs", job_id)
    with _files_lock:
        if not directory.is_dir():
            abort(404, "These saved frames no longer exist.")
        if data.get("all"):
            shutil.rmtree(directory, ignore_errors=True)
        else:
            for name in set(names):
                (directory / name).unlink(missing_ok=True)
            if not saved_frames(directory):
                shutil.rmtree(directory, ignore_errors=True)
    return jsonify({"success": True, "remaining": len(saved_frames(directory))})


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
    if host not in ("127.0.0.1", "localhost", "::1") and not password_required():
        sys.exit("Set APP_PASSWORD before listening on a network address.")
    start_cleanup()
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
