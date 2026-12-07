import io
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
            return [SimpleNamespace(boxes=FakeBoxes([classes[0]]))]

        patcher = mock.patch.object(webapp, "get_model", lambda: model)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = webapp.app.test_client()

    def video(self, frames=25):
        path = self.dir / "in.avi"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
        for _ in range(frames):
            writer.write(np.zeros((48, 64, 3), np.uint8))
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
        with self.client.get(f"/download-all/{body['job_id']}") as archive:
            self.assertEqual(len(zipfile.ZipFile(io.BytesIO(archive.data)).namelist()), 3)
        self.assertEqual(list((self.dir / "uploads").iterdir()), [])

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
