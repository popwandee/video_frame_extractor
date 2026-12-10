import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

import app as webapp
import fetch


class FakeBoxes(list):
    def __init__(self, items=(), xyxy=None):
        super().__init__(items)
        self.xyxy = xyxy if xyxy is not None else [[5, 5, 40, 40]] * len(self)
        self.conf = [0.9] * len(self)

    @property
    def cls(self):
        return list(self)


class AppTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        patcher = mock.patch.dict(webapp.app.config, DATA_DIR=self.dir, PASSWORD="")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls = []

        def model(frame, classes, **kwargs):
            self.calls.append(classes)
            far = 150 * len(self.calls)  # a new object, far from the last one, in every analysed frame
            return [SimpleNamespace(boxes=FakeBoxes([classes[0]], [[far, 0, far + 30, 20]]))]

        patcher = mock.patch.object(webapp, "get_model", lambda: model)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = webapp.app.test_client()
        webapp._verified.clear()

    def video(self, frames=25, shade=lambda n: 0):
        path = self.dir / "in.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
        for n in range(frames):
            writer.write(np.full((48, 64, 3), shade(n), np.uint8))
        writer.release()
        return path.read_bytes()

    def upload(self, data=None, name="clip.avi", **form):
        form["video"] = (io.BytesIO(self.video() if data is None else data), name)
        return self.client.post("/upload", data=form)

    def test_upload_samples_frames_and_serves_them(self):
        body = self.upload(classes="airplane", format="jpeg").get_json()
        self.assertEqual([f["frame_number"] for f in body["results"]], [1, 11, 21])
        self.assertEqual(self.calls, [[4], [4], [4]])
        self.assertEqual(body["results"][0]["detected_classes"], ["airplane"])
        with self.client.get(body["results"][0]["url"]) as image:
            self.assertEqual(image.status_code, 200)
        self.assertEqual(list((self.dir / "uploads").iterdir()), [])

    def test_similar_frames_close_in_time_form_one_group(self):
        body = self.upload().get_json()  # every frame is the same picture
        self.assertEqual(len(body["groups"]), 1)
        group = body["groups"][0]
        self.assertEqual(group["frames"], [f["name"] for f in body["results"]])
        self.assertIn(group["best"], group["frames"])
        self.assertEqual({f["group"] for f in body["results"]}, {1})

    def test_different_pictures_form_separate_groups(self):
        data = self.video(25, shade=lambda n: 255 if n >= 15 else 0)  # scene changes at frame 16
        body = self.upload(data).get_json()
        self.assertEqual([g["frames"] for g in body["groups"]],
                         [["frame_000001.png", "frame_000011.png"], ["frame_000021.png"]])
        self.assertEqual([f["group"] for f in body["results"]], [1, 1, 2])

    def test_groups_split_when_far_apart_in_time(self):
        pic = (np.zeros((24, 32), "float32"), 1.0)
        frames = [{"frame_number": n, "box_count": 1} for n in (1, 11, 91)]
        with mock.patch.dict(webapp.app.config, GROUP_MAX_GAP=2.0):
            groups = webapp.group_frames(frames, [pic] * 3, fps=10)  # 1s, then 8s gap
        self.assertEqual(groups, [[0, 1], [2]])

    def test_best_frame_has_most_detections_then_sharpness(self):
        pic = np.zeros((24, 32), "float32")
        frames = [{"frame_number": n, "box_count": c, "name": f"f{n}", "timestamp": n / 10}
                  for n, c in ((1, 1), (11, 3), (21, 3))]
        groups = webapp.describe_groups(frames, [(pic, 5.0), (pic, 1.0), (pic, 9.0)], fps=10)
        self.assertEqual(groups[0]["best"], "f21")

    def test_keep_selected_erases_the_rest(self):
        job = self.upload().get_json()["job_id"]
        chosen = ["frame_000001.png", "frame_000021.png"]
        response = self.client.post(f"/jobs/{job}/keep", json={"files": chosen})
        self.assertEqual(response.get_json()["kept"], 2)
        self.assertFalse((self.dir / "previews" / job).exists())
        self.assertEqual(sorted(p.name for p in (self.dir / "outputs" / job).glob("frame_*")), chosen)
        with self.client.get(response.get_json()["download_url"]) as archive:
            self.assertEqual(sorted(zipfile.ZipFile(io.BytesIO(archive.data)).namelist()), chosen)
        again = self.client.post(f"/jobs/{job}/keep", json={"files": chosen})
        self.assertEqual(again.status_code, 404)

    def test_bad_selection_erases_nothing(self):
        job = self.upload().get_json()["job_id"]
        for files in ([], ["../../app.py"], ["frame_000001.png", "frame_999999.png"], "x", [1]):
            response = self.client.post(f"/jobs/{job}/keep", json={"files": files})
            self.assertEqual(response.status_code, 400, files)
        self.assertEqual(len(list((self.dir / "previews" / job).glob("frame_*"))), 3)
        self.assertFalse((self.dir / "outputs").exists())

    def test_discard_and_expiry(self):
        first, second = (self.upload().get_json()["job_id"] for _ in range(2))
        self.client.post(f"/jobs/{first}/discard")
        self.assertFalse((self.dir / "previews" / first).exists())
        webapp.remove_expired()
        self.assertTrue((self.dir / "previews" / second).exists())
        os.utime(self.dir / "previews" / second, (0, 0))
        webapp.remove_expired()
        self.assertFalse((self.dir / "previews" / second).exists())

    def test_bad_input_is_rejected_with_json(self):
        for response in (self.upload(b"x", "a.exe"), self.upload(b"junk", "a.mp4"),
                         self.upload(classes="bird"), self.upload(quality="high")):
            self.assertEqual(response.status_code, 400)
            self.assertIn("error", response.get_json())

    def test_other_files_cannot_be_read(self):
        for url in ("/download/app.py", "/outputs/../app.py", "/outputs/%2e%2e/app.py",
                    "/download-all/.."):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_password_and_cross_site_posts(self):
        response = self.client.post("/upload", headers={"Origin": "https://evil.example"})
        self.assertEqual(response.status_code, 403)
        webapp.app.config["PASSWORD"] = "pw"
        self.assertEqual(self.client.get("/").status_code, 401)
        self.assertEqual(self.client.get("/", auth=("any", "pw")).status_code, 200)

    def test_password_can_be_changed(self):
        webapp.app.config["PASSWORD"] = "old-password"
        old, new = ("any", "old-password"), ("any", "new-password-1")
        post = lambda **body: self.client.post("/settings/password", json=body, auth=old)
        with mock.patch.object(webapp.time, "sleep") as sleep:
            self.assertEqual(post(current="wrong", new="new-password-1").status_code, 403)
            sleep.assert_called_once()
        self.assertEqual(post(current="old-password", new="short").status_code, 400)
        self.assertEqual(post(current="old-password", new="old-password").status_code, 400)
        self.assertEqual(post(current=1, new="new-password-1").status_code, 400)
        self.assertEqual(self.client.post("/settings/password", json={"current": "x", "new": "yyyyyyyy"}
                                          ).status_code, 401)
        self.assertFalse((self.dir / "password.json").exists())

        self.assertEqual(post(current="old-password", new="new-password-1").status_code, 200)
        self.assertNotIn("new-password-1", (self.dir / "password.json").read_text())
        self.assertEqual(self.client.get("/", auth=old).status_code, 401)
        self.assertEqual(self.client.get("/", auth=new).status_code, 200)
        self.assertEqual(self.client.get("/", auth=new).status_code, 200)  # cached check

    def test_password_can_be_set_when_none_exists(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        response = self.client.post("/settings/password", json={"current": "", "new": "first-password"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)  # this browser stays signed in
        stranger = webapp.app.test_client()
        self.assertEqual(stranger.get("/").status_code, 401)
        self.assertEqual(stranger.get("/", auth=("u", "first-password")).status_code, 200)

    def test_login_page_session_and_logout(self):
        webapp.app.config["PASSWORD"] = "secret-pass"
        html = {"Accept": "text/html"}
        response = self.client.get("/", headers=html)  # a browser is sent to the landing page
        self.assertEqual((response.status_code, response.location), (302, "/login"))
        self.assertEqual(self.client.get("/").status_code, 401)  # other clients get JSON
        self.assertEqual(self.client.get("/login").status_code, 200)
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/static/css/style.css").status_code, 200)

        with mock.patch.object(webapp.time, "sleep"):
            bad = self.client.post("/login", data={"password": "nope"})
        self.assertEqual(bad.status_code, 401)
        self.assertIn("Wrong password", bad.get_data(as_text=True))
        self.assertEqual(self.client.get("/", headers=html).status_code, 302)

        good = self.client.post("/login", data={"password": "secret-pass"})
        self.assertEqual((good.status_code, good.location), (302, "/"))
        page = self.client.get("/", headers=html)
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="logout-btn"', page.get_data(as_text=True))
        self.assertEqual(self.client.get("/login").status_code, 302)  # already signed in

        self.assertEqual(self.client.post("/logout").status_code, 302)
        self.assertEqual(self.client.get("/", headers=html).status_code, 302)
        self.assertEqual(self.client.post("/jobs/" + "0" * 32 + "/discard").status_code, 401)

    def test_changing_password_ends_other_sessions(self):
        webapp.app.config["PASSWORD"] = "secret-pass"
        mine, other = webapp.app.test_client(), webapp.app.test_client()
        for client in (mine, other):
            client.post("/login", data={"password": "secret-pass"})
        response = mine.post("/settings/password", json={"current": "secret-pass", "new": "another-pass"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mine.get("/").status_code, 200)   # stays signed in
        self.assertEqual(other.get("/").status_code, 401)  # must sign in again

    def test_no_login_without_password(self):
        self.assertEqual(self.client.get("/login").status_code, 302)
        self.assertNotIn("logout-btn", self.client.get("/").get_data(as_text=True))

    def test_saved_frames_can_be_reviewed_and_deleted(self):
        body = self.upload(name="my clip.avi").get_json()
        job = body["job_id"]
        names = [f["name"] for f in body["results"]]
        self.assertEqual(self.client.get("/library").get_json()["jobs"], [])  # previews are not saved yet
        self.client.post(f"/jobs/{job}/keep", json={"files": names[:2]})

        library = self.client.get("/library").get_json()
        self.assertEqual((library["total_frames"], len(library["jobs"])), (2, 1))
        saved = library["jobs"][0]
        self.assertEqual(saved["source"], "my_clip.avi")
        self.assertEqual([f["name"] for f in saved["frames"]], names[:2])
        self.assertEqual(saved["frames"][0]["frame_number"], 1)
        self.assertEqual(saved["frames"][0]["detected_classes"], ["car"])
        self.assertEqual(library["total_bytes"], saved["size"])
        with self.client.get(saved["frames"][0]["url"]) as image:
            self.assertEqual(image.status_code, 200)

        bad = self.client.post(f"/library/{job}/delete", json={"files": ["../../app.py"]})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.post(f"/library/{job}/delete", json={}).status_code, 400)
        self.assertEqual(self.client.post(f"/library/{'0' * 32}/delete", json={"all": True}).status_code, 404)

        one = self.client.post(f"/library/{job}/delete", json={"files": names[:1]})
        self.assertEqual(one.get_json()["remaining"], 1)
        self.assertFalse((self.dir / "outputs" / job / names[0]).exists())
        gone = self.client.post(f"/library/{job}/delete", json={"files": names[1:2]})
        self.assertEqual(gone.get_json()["remaining"], 0)
        self.assertFalse((self.dir / "outputs" / job).exists())
        self.assertEqual(self.client.get("/library").get_json()["jobs"], [])

    def test_delete_whole_saved_batch_and_url_source_hides_query(self):
        with mock.patch.object(webapp, "download", lambda url, path, limit: path.write_bytes(self.video())):
            job = self.client.post("/process-url", json={"url": "https://host.example/a/v.avi?token=secret"}
                                   ).get_json()["job_id"]
        self.client.post(f"/jobs/{job}/keep", json={"files": ["frame_000001.png"]})
        self.assertEqual(self.client.get("/library").get_json()["jobs"][0]["source"], "host.example/a/v.avi")
        self.assertEqual(self.client.post(f"/library/{job}/delete", json={"all": True}).status_code, 200)
        self.assertFalse((self.dir / "outputs" / job).exists())

    def test_saved_files_need_login(self):
        webapp.app.config["PASSWORD"] = "pw-for-library"
        for url in ("/library", "/outputs/" + "0" * 32 + "/frame_000001.png"):
            self.assertEqual(self.client.get(url).status_code, 401, url)
        self.assertEqual(self.client.post("/library/" + "0" * 32 + "/delete", json={"all": True}).status_code, 401)

    def object_model(self, boxes, cls=4):
        """Objects model showing boxes[n] (a list of boxes) in the n-th analysed frame."""
        calls = iter(boxes)

        def model(frame, classes, **kwargs):
            xyxy = next(calls)
            return [SimpleNamespace(boxes=FakeBoxes([cls] * len(xyxy), xyxy))]

        patcher = mock.patch.object(webapp, "get_model", lambda: model)
        patcher.start()
        self.addCleanup(patcher.stop)

    def noise_video(self, frames=25):
        path = self.dir / "in.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
        rng = np.random.default_rng(2)
        for _ in range(frames):
            writer.write(rng.integers(0, 255, (48, 64, 3), dtype=np.uint8))
        writer.release()
        return path.read_bytes()

    def test_object_standing_still_is_saved_once(self):
        self.object_model([[[10, 10, 40, 30]]] * 5)
        body = self.upload(self.noise_video(45), classes="airplane").get_json()
        self.assertEqual(len(body["results"]), 1)
        self.assertEqual(body["results"][0]["track_ids"], [1])
        self.assertEqual(body["results"][0]["detected_classes"], ["airplane"])

    def test_object_boxes_are_drawn_on_the_full_frame(self):
        self.object_model([[[10, 10, 40, 30]]] * 3)
        body = self.upload(classes="airplane", format="png").get_json()
        with self.client.get(body["results"][0]["url"]) as image:
            frame = cv2.imdecode(np.frombuffer(image.data, np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(frame.shape, (48, 64, 3))
        b, g, r = (int(v) for v in frame[30 + 2, 25])  # on the bottom edge of the box
        self.assertGreater(b - r, 150)                  # blue airplane box (BGR), nothing else is drawn here

    def test_airplane_is_saved_when_whole_not_when_cut_by_the_edge(self):
        cut_left, whole, cut_right = [[-10, 5, 40, 35]], [[10, 5, 50, 35]], [[30, 5, 70, 35]]
        self.object_model([cut_left, whole, cut_right])
        body = self.upload(self.noise_video(), classes="airplane").get_json()
        self.assertEqual([f["frame_number"] for f in body["results"]], [11])

    def plate_models(self, boxes=None):
        """Fake plate and vehicle models. boxes[n] lists the plate boxes of the n-th analysed frame."""
        class Boxes(FakeBoxes):
            def __init__(self, cls, xyxy):
                super().__init__([cls] * len(xyxy))
                self.xyxy, self.conf = xyxy, [0.9] * len(xyxy)

        calls = iter(boxes or [[[10, 10, 40, 30]]] * 50)
        plate = lambda frame, **kw: [SimpleNamespace(boxes=Boxes(0, next(calls)))]
        car = lambda frame, **kw: [SimpleNamespace(boxes=Boxes(2, [[0, 0, 60, 45]]))]
        for target, value in (("get_plate_model", lambda: plate), ("get_model", lambda: car)):
            patcher = mock.patch.object(webapp, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def texture_video(self, sharp_frames, frames=45):
        """Video whose plate area (10..40 x 10..30) is crisp noise only in sharp_frames."""
        path = self.dir / "in.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
        rng = np.random.default_rng(1)
        for n in range(frames):
            image = np.full((48, 64, 3), 90, np.uint8)
            if n in sharp_frames:
                image[10:30, 10:40] = rng.integers(0, 255, (20, 30, 3), dtype=np.uint8)
            writer.write(image)
        writer.release()
        return path.read_bytes()

    def test_one_plate_seen_in_many_frames_keeps_only_its_clearest(self):
        self.plate_models()
        body = self.upload(self.texture_video({20}), method="plate").get_json()  # 5 analysed frames
        self.assertEqual([f["frame_number"] for f in body["results"]], [21])
        self.assertEqual(body["results"][0]["track_ids"], [1])
        self.assertEqual(body["results"][0]["clarity"], 100)
        self.assertEqual(len(list((self.dir / "plate_previews" / body["job_id"]).glob("frame_*"))), 1)

    def test_different_plates_are_tracked_separately(self):
        near, far = [[10, 10, 40, 30]], [[10, 10, 40, 30], [200, 200, 230, 220]]
        self.plate_models([near, near, far, far, near])
        body = self.upload(self.texture_video(set(range(45))), method="plate").get_json()
        tracks = sorted(t for f in body["results"] for t in f["track_ids"])
        self.assertEqual(tracks, [1, 2])  # the second plate appeared once, as its own track

    def test_plate_results_have_boxes_and_their_own_folders(self):
        self.plate_models()
        body = self.upload(method="plate").get_json()
        self.assertEqual(body["method"], "plate")
        self.assertEqual(body["results"][0]["detected_classes"], ["license_plate", "vehicle"])
        self.assertTrue((self.dir / "plate_previews" / body["job_id"]).is_dir())
        self.assertFalse((self.dir / "previews").exists())
        with self.client.get(body["results"][0]["url"]) as image:
            frame = cv2.imdecode(np.frombuffer(image.data, np.uint8), cv2.IMREAD_COLOR)
        red = lambda y, x: int(frame[y, x][2]) - int(frame[y, x][0])
        self.assertGreater(red(35, 25), 150)          # box line, outside the plate (10..40, 10..30)
        self.assertLess(abs(red(30, 25)), 40)         # plate edge is not covered
        self.assertLess(abs(red(20, 25)), 40)         # plate area is untouched
        self.assertEqual(frame.shape, (48, 64, 3))                           # full frame
        keep = self.client.post(f"/jobs/{body['job_id']}/keep",
                                json={"files": [body["results"][0]["name"]]})
        self.assertEqual(keep.status_code, 200)
        self.assertTrue((self.dir / "plate_outputs" / body["job_id"]).is_dir())
        self.assertFalse((self.dir / "outputs").exists())
        job = self.client.get("/library").get_json()["jobs"][0]
        self.assertEqual(job["method"], "plate")
        self.assertEqual(self.client.get(job["frames"][0]["url"]).status_code, 200)
        self.assertEqual(self.client.get(job["download_url"]).status_code, 200)
        self.assertEqual(self.client.post(f"/library/{body['job_id']}/delete",
                                          json={"all": True}).status_code, 200)
        self.assertFalse((self.dir / "plate_outputs" / body["job_id"]).exists())

    def test_plate_method_needs_model_weights(self):
        with mock.patch.dict(webapp.app.config, PLATE_MODEL_PATH=str(self.dir / "none.pt")), \
                mock.patch.object(webapp, "_plate_model", None):
            response = self.upload(method="plate")
        self.assertEqual(response.status_code, 400)
        self.assertIn("license plate model", response.get_json()["error"].lower())
        self.assertEqual(self.upload(method="bogus").status_code, 400)

    def test_page_has_tabs(self):
        page = self.client.get("/").get_data(as_text=True)
        for tab in ("home", "url", "results", "saved", "settings"):
            self.assertIn(f'id="tab-{tab}"', page)
        self.assertIn('id="password-form"', page)
        self.assertIn('name="method" value="plate"', page)
        for part in ("library-categories", "library-batches", "library-batch"):
            self.assertIn(f'id="{part}"', page)

    def test_network_listening_needs_password(self):
        with mock.patch.dict("os.environ", HOST="0.0.0.0"), self.assertRaises(SystemExit):
            webapp.main()

    def test_private_and_non_http_urls_are_refused(self):
        for url in ("file:///etc/passwd", "ftp://example.com/a.mp4", "http://127.0.0.1/a.mp4",
                    "http://localhost:5000/health", "http://169.254.169.254/",
                    "http://192.168.1.1/a.mp4", "http://[::1]/a.mp4",
                    "http://[::ffff:127.0.0.1]/a.mp4"):
            with self.assertRaises(fetch.FetchError, msg=url):
                fetch.download(url, self.dir / "x", 100)
            response = self.client.post("/process-url", json={"url": url})
            self.assertEqual(response.status_code, 400, url)


if __name__ == "__main__":
    unittest.main()
