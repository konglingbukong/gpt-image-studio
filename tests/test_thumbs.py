"""Gallery thumbnails: the page uploads a small copy to /api/thumb, /thumb/<name> serves it, originals are cacheable."""
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TINY_WEBP = "data:image/webp;base64," + base64.b64encode(b"RIFF\x1a\x00\x00\x00WEBPVP8L\x0d\x00\x00\x00/\x00\x00\x00\x10\x07\x10\x11\x11\x88\x88\xfe\x07\x00").decode()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Thumbs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.out = cls.tmp / "out"
        cls.out.mkdir()
        (cls.out / "20260101-000000_a.png").write_bytes(b"\x89PNG fake")
        (cls.tmp / "secret.png").write_bytes(b"outside")
        (cls.tmp / "config.json").write_text(json.dumps({"out_dir": str(cls.out), "lang": "en"}))
        cls.port = free_port()
        env = {**os.environ, "GPT_IMAGE_CONFIG": str(cls.tmp / "config.json"), "GPT_IMAGE_PORT": str(cls.port),
               "GPT_IMAGE_AUTO_DOWNLOAD": "0", "GPT_IMAGE_LIBRARY_DIR": str(cls.tmp / "lib")}
        cls.proc = subprocess.Popen([sys.executable, str(ROOT / "web" / "server.py"), "--no-browser"], env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.url("/api/settings"), timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def url(cls, path):
        return f"http://127.0.0.1:{cls.port}{path}"

    def post(self, path, body):
        req = urllib.request.Request(self.url(path), data=json.dumps(body).encode(), method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())

    def get(self, path):
        try:
            with urllib.request.urlopen(self.url(path), timeout=5) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers, e.read()

    def test_round_trip(self):
        self.assertEqual(self.get("/thumb/20260101-000000_a.png")[0], 404)
        self.assertEqual(self.post("/api/thumb", {"name": "20260101-000000_a.png", "data": TINY_WEBP}), {"ok": True})
        code, headers, body = self.get("/thumb/20260101-000000_a.png")
        self.assertEqual((code, headers["Content-Type"]), (200, "image/webp"))
        self.assertTrue(body.startswith(b"RIFF"))
        self.assertTrue((self.out / ".thumbs" / "20260101-000000_a.png.webp").is_file())

    def test_original_is_cacheable(self):
        code, headers, _ = self.get("/img/20260101-000000_a.png")
        self.assertEqual(code, 200)
        self.assertIn("immutable", headers["Cache-Control"])
        self.assertEqual(self.get("/api/settings")[1]["Cache-Control"], "no-store")

    def test_rejects_bad_input(self):
        for body in ({"name": "../secret.png", "data": TINY_WEBP}, {"name": "missing.png", "data": TINY_WEBP},
                     {"name": ".trash", "data": TINY_WEBP}, {"name": "20260101-000000_a.png", "data": "data:text/html;base64,PGI+"},
                     {"name": "20260101-000000_a.png", "data": "data:image/webp;base64,!!!"}):
            self.assertIn("error", self.post("/api/thumb", body), body)
        self.assertEqual(self.get("/thumb/..%2Fsecret.png")[0], 404)
        self.assertFalse((self.tmp / "secret.png.webp").exists())


if __name__ == "__main__":
    unittest.main()
