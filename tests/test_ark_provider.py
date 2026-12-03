"""Seedream (Volcano Engine Ark) provider: size rules, request bodies, prices, the JS copy in web/backend.js,
and gen.py end to end against a local fake Ark server (no network, no key, no cost)."""
import base64
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import providers  # noqa: E402
from providers import ProviderError, ark_cost, ark_payload, ark_size  # noqa: E402

M55, PRO, FLASH, V40 = providers.ARK_MODEL_IDS


def png():
    raw = b"\x00\xff\x80\x00" * 1
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class Sizes(unittest.TestCase):
    def test_family(self):
        self.assertEqual(providers.ark_family(M55), "seedream-5-5")
        self.assertEqual(providers.ark_family("dola-seedream-5-0-pro-260628"), "seedream-5-0-pro")
        self.assertEqual(providers.ark_family("doubao-seedream-5.0-flash"), "seedream-5-0-flash")
        self.assertIsNone(providers.ark_family("gpt-image-2.6-sunburst"))

    def test_tiers(self):
        self.assertEqual(ark_size("4K 9:16", M55), "2160x3840")
        self.assertEqual(ark_size("4K 16:9", M55), "3840x2160")
        self.assertEqual(ark_size("auto", M55), ark_size("2K 1:1", M55))
        self.assertEqual(ark_size("1K 16:1", M55), "4096x256")
        for model in (M55, PRO, FLASH, V40):
            for tier in ("1K", "1.5K", "2K"):
                for ratio in ("1:1", "16:9", "9:16", "3:4", "21:9", "16:1"):
                    w, h = (int(v) for v in ark_size(f"{tier} {ratio}", model).split("x"))
                    self.assertEqual((w % 16, h % 16), (0, 0))
                    self.assertGreaterEqual(w * h, providers.ARK_MIN_PX)
                    self.assertLessEqual(w * h, providers.ark_spec(model)["max_px"])

    def test_limits(self):
        with self.assertRaises(ProviderError) as e:
            ark_size("4K 1:1", PRO)
        self.assertEqual(e.exception.key, "ark_tier_max")
        with self.assertRaises(ProviderError) as e:
            ark_size("4000x200", M55)
        self.assertEqual(e.exception.kw["why"][0], "ark_ratio")
        with self.assertRaises(ProviderError) as e:
            ark_size("800x800", M55)
        self.assertEqual(e.exception.kw["why"][0], "size_px")
        for bad in ("huge", "3K 1:1", "2K 0:1"):
            with self.assertRaises(ProviderError):
                ark_size(bad, M55)


class Payload(unittest.TestCase):
    def p(self, model, **kw):
        return {"model": model, "prompt": "cat", "size": "2048x2048", **kw}

    def test_defaults(self):
        b = ark_payload(self.p(M55), [], {})
        self.assertEqual(b["response_format"], "b64_json")
        self.assertIs(b["watermark"], False)
        self.assertEqual(b["output_format"], "png")
        self.assertNotIn("image", b)
        self.assertNotIn("optimize_prompt_options", b)
        self.assertIs(ark_payload(self.p(M55), [], {"ark_watermark": True})["watermark"], True)

    def test_refs(self):
        self.assertEqual(ark_payload(self.p(M55), ["data:a"], {})["image"], "data:a")
        self.assertEqual(ark_payload(self.p(M55), ["data:a", "data:b"], {})["image"], ["data:a", "data:b"])
        with self.assertRaises(ProviderError):
            ark_payload(self.p(M55), ["x"] * 11, {})
        ark_payload(self.p(V40), ["x"] * 14, {})

    def test_background_and_format(self):
        b = ark_payload(self.p(M55, background="transparent", output_format="jpeg"), [], {})
        self.assertEqual((b["background"], b["output_format"]), ("transparent", "png"))
        with self.assertRaises(ProviderError) as e:
            ark_payload(self.p(PRO, background="transparent"), [], {})
        self.assertEqual(e.exception.key, "ark_no_transparent")
        self.assertEqual(ark_payload(self.p(PRO, output_format="jpeg"), [], {})["output_format"], "jpeg")
        b = ark_payload(self.p(V40, output_format="png"), [], {})
        self.assertNotIn("output_format", b)
        self.assertEqual(b["sequential_image_generation"], "disabled")
        self.assertEqual(providers.ark_output_format(self.p(V40)), "jpeg")

    def test_optimize(self):
        self.assertEqual(ark_payload(self.p(PRO, optimize="fast"), [], {})["optimize_prompt_options"], {"mode": "fast"})
        self.assertEqual(ark_payload(self.p(PRO), [], {"ark_optimize": "fast"})["optimize_prompt_options"]["mode"], "fast")
        self.assertNotIn("optimize_prompt_options", ark_payload(self.p(M55, optimize="fast"), [], {}))


class Prices(unittest.TestCase):
    def test_cost(self):
        self.assertEqual(ark_cost(M55, ["2160x3840"], 2, {}), 0.62)
        self.assertEqual(ark_cost(M55, ["2048x2048"], 0, {}), 0.23)
        self.assertEqual(ark_cost(M55, ["1600x1600"], 0, {}), 0.13)
        self.assertEqual(ark_cost(PRO, ["1440x1440"], 2, {}), 0.32)   # first reference is free
        self.assertEqual(ark_cost(PRO, ["2048x2048"], 0, {}), 0.60)
        self.assertEqual(ark_cost(PRO, ["1440x1440"], 1, {}), 0.30)
        self.assertEqual(ark_cost(FLASH, ["2048x2048"] * 3, 0, {}), 0.36)
        self.assertEqual(ark_cost(M55, ["2048x2048", "2048x2048"], 1, {}, calls=2), 0.56)

    def test_override(self):
        cfg = {"ark_prices": {"seedream-5-0-flash": {"out": [[None, 0.1]]}}}
        self.assertEqual(ark_cost(FLASH, ["2048x2048"], 0, cfg), 0.1)


NODE = shutil.which("node") or next((p for p in (Path.home() / ".local/node/bin/node",) if p.exists()), None)


@unittest.skipUnless(NODE, "node not installed")
class JsCopyMatches(unittest.TestCase):
    """web/backend.js keeps a JavaScript copy of the tables for browser mode; both must give the same answers."""

    def test_same_answers(self):
        cases = [(m, s) for m in (M55, PRO, FLASH, V40)
                 for s in ("auto", "1K 1:1", "1.5K 16:9", "2K 9:16", "2K 21:9", "4K 9:16", "4K 1:1",
                           "1K 16:1", "2160x3840", "800x800", "4000x200", "nonsense")]
        costs = [(M55, ["2160x3840"], 2), (M55, ["2048x2048"], 0), (PRO, ["2048x2048"], 2),
                 (PRO, ["1440x1440"], 1), (FLASH, ["2048x2048"], 3), (V40, ["4096x4096"], 0)]
        payloads = [({"model": m, "prompt": "x", "size": "2048x2048", "background": bg, "output_format": f, "optimize": o}, refs)
                    for m in (M55, PRO, V40) for bg in (None, "opaque", "transparent") for f in ("png", "jpeg")
                    for o in (None, "fast") for refs in ([], ["data:a"], ["data:a", "data:b"])]

        def py(fn, *a):
            try:
                return fn(*a)
            except ProviderError:
                return "ERR"
        want = {"sizes": [py(ark_size, s, m) for m, s in cases],
                "costs": [ark_cost(m, s, n, {}) for m, s, n in costs],
                "payloads": [py(ark_payload, p, r, {}) for p, r in payloads]}
        script = """
const fs = require("fs"), vm = require("vm");
const ctx = {console, window: {}, localStorage: {getItem() { return null; }, setItem() {}}, indexedDB: {},
  navigator: {language: "en"}, location: {href: "http://localhost/"}, document: {}, fetch() {}, setTimeout, URL};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8") + ";globalThis.BB = BB;", ctx);
const A = ctx.BB.ark, inp = JSON.parse(fs.readFileSync(0, "utf8"));
const js = (f) => { try { return f(); } catch (e) { return "ERR"; } };
const clean = (o) => o === "ERR" ? o : JSON.parse(JSON.stringify(o));
console.log(JSON.stringify({
  sizes: inp.cases.map(([m, s]) => js(() => A.size(s, m))),
  costs: inp.costs.map(([m, s, n]) => A.cost(m, s, n, {})),
  payloads: inp.payloads.map(([p, r]) => clean(js(() => A.payload(p, r, {})))),
}));"""
        out = subprocess.run([str(NODE), "-e", script, str(ROOT / "web" / "backend.js")], capture_output=True, text=True,
                             input=json.dumps({"cases": cases, "costs": costs, "payloads": payloads}), timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertEqual(got["sizes"], want["sizes"])
        self.assertEqual(got["costs"], want["costs"])
        for g, w, case in zip(got["payloads"], want["payloads"], payloads):
            self.assertEqual(g, w, case)


class FakeArk(BaseHTTPRequestHandler):
    mode = "ok"
    seen = []

    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        d = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)

    def do_GET(self):
        self.reply(200, {"object": "list", "data": [{"id": M55}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        FakeArk.seen.append((self.headers.get("Authorization"), body))
        if FakeArk.mode == "sensitive":
            return self.reply(400, {"error": {"code": "OutputImageSensitiveContentDetected", "message": "blocked"}})
        d = json.dumps({"model": body["model"], "data": [{"b64_json": base64.b64encode(png()).decode(), "size": body["size"]}],
                        "usage": {"generated_images": 1, "output_tokens": 100}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d[: len(d) // 2] if FakeArk.mode == "truncate" else d)


class EndToEnd(unittest.TestCase):
    """gen.py --json against the fake server: files, records and CNY totals."""

    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeArk)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.tmp = Path(tempfile.mkdtemp())
        cls.out = cls.tmp / "out"
        (cls.tmp / "config.json").write_text(json.dumps({
            "lang": "en", "out_dir": str(cls.out), "proxy": "",
            "ark_api_url": f"http://127.0.0.1:{cls.srv.server_port}/api/v3"}))
        cls.ref = cls.tmp / "ref.png"
        cls.ref.write_bytes(png())

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_gen(self, *args, mode="ok"):
        FakeArk.mode, FakeArk.seen = mode, []
        env = {**os.environ, "GPT_IMAGE_CONFIG": str(self.tmp / "config.json"), "ARK_API_KEY": "fake-key",
               "NO_PROXY": "*", "no_proxy": "*"}
        env.pop("GPT_IMAGE_LANG", None)
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "gen.py"), "--prompt", "a cat", "--json", *args],
                             capture_output=True, text=True, env=env, timeout=60)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_generate_with_refs(self):
        r = self.run_gen("--model", M55, "--size", "4K 9:16", "--ref", str(self.ref), "--ref", str(self.ref), "--name", "e2e")
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["size"], r["currency"], r["provider"], r["cost_cny"], r["cost_usd"]),
                         ("2160x3840", "CNY", "ark", 0.62, None))
        auth, body = FakeArk.seen[0]
        self.assertEqual(auth, "Bearer fake-key")
        self.assertEqual(len(body["image"]), 2)
        self.assertTrue(body["image"][0].startswith("data:image/png;base64,"))
        self.assertTrue(Path(r["files"][0]).is_file())
        rec = json.loads(Path(r["record"]).read_text())
        self.assertEqual((rec["provider"], rec["currency"], rec["cost_cny"], rec["cost_usd"]), ("ark", "CNY", 0.62, 0))
        self.assertGreaterEqual(r["today_cny"], 0.62)

    def test_n_images(self):
        r = self.run_gen("--model", FLASH, "--size", "2K 1:1", "--n", "3")
        self.assertTrue(r["ok"], r)
        self.assertEqual((len(r["files"]), len(FakeArk.seen), r["cost_cny"]), (3, 3, 0.36))

    def test_errors_before_sending(self):
        for args in (["--model", PRO, "--size", "4K 1:1"], ["--model", PRO, "--background", "transparent"],
                     ["--model", M55, "--ref", str(self.ref), "--mask", str(self.ref)]):
            r = self.run_gen(*args)
            self.assertFalse(r["ok"], args)
            self.assertEqual(FakeArk.seen, [], args)

    def test_blocked(self):
        r = self.run_gen("--model", M55, "--size", "2K 1:1", mode="sensitive")
        self.assertFalse(r["ok"])
        self.assertIn("content review", r["error"])
        self.assertNotIn("relay", r["error"])

    def test_lost_image_is_counted(self):
        r = self.run_gen("--model", M55, "--size", "4K 16:9", "--name", "lost", mode="truncate")
        self.assertFalse(r["ok"])
        recs = [json.loads(p.read_text()) for p in self.out.glob("*_lost.json")]
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["cost_cny"], 0.52)
        self.assertTrue(recs[0].get("charged"))

    def test_dry_run_and_check(self):
        r = self.run_gen("--model", M55, "--size", "2K 16:9", "--dry-run")
        self.assertTrue(r["ok"])
        self.assertEqual(FakeArk.seen, [])
        r = self.run_gen("--model", M55, "--check")
        self.assertTrue(r["ok"], r)


if __name__ == "__main__":
    unittest.main()
