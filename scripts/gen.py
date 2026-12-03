"""Generate images with the official OpenAI Images API, or ByteDance Seedream on Volcano Engine Ark
(pick a doubao-seedream-… model). Python standard library only.

Examples:
  python gen.py --prompt-file p.txt --size "2K 16:9" --quality high --name cover
  python gen.py --prompt "an orange cat" --size 1024x1024 --quality low
  python gen.py --prompt-file p.txt --ref a.png --ref b.jpg --size "2K 9:16"   # with references (edits endpoint)
  python gen.py --prompt-file p.txt --model doubao-seedream-5-5-261028 --size "4K 9:16"     # Seedream (Ark)
  python gen.py --check                                                        # test key + network, free
  python gen.py ... --json                                                     # one-line JSON result for tools
"""
import argparse
import base64
import contextlib
import json
import re
import math
import mimetypes
import os
import stat
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from messages import set_lang, tr  # noqa: E402
import providers  # noqa: E402

HERE = Path(__file__).resolve().parent
# GPT_IMAGE_CONFIG points to another config file, e.g. to run a second instance with its own folder
CONFIG_FILE = Path(os.environ.get("GPT_IMAGE_CONFIG") or HERE.parent / "config.json")
API = "https://api.openai.com/v1"

# Size limits (gpt-image-2.5): sides are multiples of 16, long side <= 3840, ratio <= 3:1, total pixels in this range
MIN_PIXELS, MAX_PIXELS, MAX_EDGE = 655_360, 8_294_400, 3840
TIER_LONG_EDGE = {"1K": 1536, "2K": 2560, "4K": 3840}


# USD per 1M tokens — gpt-image-2.5 list prices at the time of writing; override with "rates" in config.json
DEFAULT_RATES = {"text_in": 5, "image_in": 8, "image_out": 30}


def calc_cost(usage, cfg, n=1):
    """USD cost of one call.

    rates.per_image > 0 (typical for relay services that bill per image) → per_image × n images.
    Otherwise from the token usage OpenAI returns; None if there is no usage (some relays omit it).
    """
    rates = {**DEFAULT_RATES, **(cfg.get("rates") or {})}
    per_image = float(rates.get("per_image") or 0)
    if per_image > 0:
        return round(per_image * max(int(n or 1), 1), 5)
    if not usage:
        return None
    ind = usage.get("input_tokens_details") or {}
    outd = usage.get("output_tokens_details") or {}
    text_in = ind.get("text_tokens", usage.get("input_tokens", 0) - ind.get("image_tokens", 0))
    img_in = ind.get("image_tokens", 0)
    img_out = outd.get("image_tokens", usage.get("output_tokens", 0))
    usd = (text_in * rates["text_in"] + img_in * rates["image_in"] + img_out * rates["image_out"]) / 1_000_000
    return round(usd, 5)


FX_SYMBOL = {"CNY": "¥", "JPY": "¥", "KRW": "₩", "RUB": "₽", "EUR": "€", "GBP": "£", "TWD": "NT$", "HKD": "HK$"}


def fmt_cost(usd, cfg):
    """$0.0560 (≈ ¥0.40). Second currency from fx_code / fx_rate; older configs with only usd_to_cny mean CNY."""
    code, rate = cfg.get("fx_code"), cfg.get("fx_rate")
    if code is None and cfg.get("usd_to_cny"):
        code, rate = "CNY", cfg["usd_to_cny"]
    if not code or not rate:
        return f"${usd:.4f}"
    v = usd * float(rate)
    return f"${usd:.4f} (≈ {FX_SYMBOL.get(code, code + ' ')}{v:,.0f})" if float(rate) >= 100 else f"${usd:.4f} (≈ {FX_SYMBOL.get(code, code + ' ')}{v:.2f})"


def spend_summary(out_dir):
    """Spending today / this month / total, summed from the JSON records in the output folder."""
    today = datetime.now().strftime("%Y%m%d")
    month = today[:6]
    tot = {"today": 0.0, "month": 0.0, "all": 0.0, "count_today": 0, "cny_today": 0.0, "cny_month": 0.0, "cny_all": 0.0}
    for f in Path(out_dir).glob("*.json"):
        try:
            m = json.loads(f.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        if m.get("currency") == "CNY":  # Seedream (Volcano Engine Ark) bills in yuan; kept apart from USD
            y = m.get("cost_cny") or 0
            tot["cny_all"] += y
            if m.get("time", "").startswith(month):
                tot["cny_month"] += y
            if m.get("time", "").startswith(today):
                tot["cny_today"] += y
            c = 0
        else:
            c = m.get("cost_usd")
            if c is None:
                c = calc_cost(m.get("usage"), {}) or 0
        tot["all"] += c
        if m.get("time", "").startswith(month):
            tot["month"] += c
        if m.get("time", "").startswith(today):
            tot["today"] += c
            if m.get("status") != "failed" or m.get("charged"):  # plain failures aren't charged; lost ones are
                tot["count_today"] += 1
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in tot.items()}


def fmt_cny(v):
    return f"¥{v:.2f}"


def fmt_spend(usd, cny, cfg):
    """$0.12 (≈ ¥0.85) + ¥0.46 — whichever currencies were actually spent."""
    parts = []
    if usd or not cny:
        parts.append(fmt_cost(usd, cfg))
    if cny:
        parts.append(fmt_cny(cny))
    return " + ".join(parts)


def _replace_config(tmp, path):
    # Windows editors and antivirus scanners may briefly hold the destination.
    deadline = time.monotonic() + 2
    while True:
        try:
            return os.replace(tmp, path)
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


def _read_config():
    try:
        with CONFIG_FILE.open(encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


_config_mutex = threading.Lock()


@contextlib.contextmanager
def _config_lock(write):
    path = CONFIG_FILE.resolve()
    with _config_mutex:
        try:
            handle = path.with_name(f".{path.name}.lock").open("a+b" if write else "rb")
        except FileNotFoundError:
            if write:
                raise
            # No writer yet. Read-only installations also work without a lock file.
            yield
            return
        with handle:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if write else msvcrt.LK_RLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX)
            yield


def read_config():
    if os.name == "nt":
        # Windows cannot replace the destination while a reader has it open.
        with _config_lock(write=False):
            return _read_config()
    return _read_config()


def load_config():
    global API
    cfg = read_config()
    API = (cfg.get("api_url") or "https://api.openai.com/v1").rstrip("/")
    set_lang(cfg)
    return cfg


def save_config(cfg):
    path = CONFIG_FILE.resolve()
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        if path.exists():
            os.chmod(tmp, stat.S_IMODE(path.stat().st_mode))
        _replace_config(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextlib.contextmanager
def edit_config():
    """Serialize read/modify/write across the MCP process and web settings requests."""
    with _config_lock(write=True):
        cfg = _read_config()
        yield cfg
        save_config(cfg)


def load_key(cfg):
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"].strip()
    if cfg.get("api_key"):
        return cfg["api_key"].strip()
    key_file = cfg.get("key_file")
    if key_file and Path(key_file).exists():
        for line in Path(key_file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("OPENAI_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit(tr("no_key"))


def load_ark_key(cfg):
    if os.environ.get("ARK_API_KEY"):
        return os.environ["ARK_API_KEY"].strip()
    if cfg.get("ark_api_key"):
        return cfg["ark_api_key"].strip()
    sys.exit(tr("no_ark_key"))


def ark_base(cfg):
    return (cfg.get("ark_api_url") or providers.ARK_URL).rstrip("/")


def provider_msg(e):
    """Text for a providers.ProviderError."""
    kw = dict(e.kw)
    if "why" in kw:
        key, sub = kw.pop("why")
        kw["p"] = tr(key, **sub)
    return tr(e.key, **kw)


def build_opener(cfg):
    global CFG_PROXY
    proxy = os.environ.get("GPT_IMAGE_PROXY") or cfg.get("proxy")
    CFG_PROXY = proxy or ""
    if proxy:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener()  # no proxy configured: follow the system proxy settings


def _snap(v):
    return max(16, int(v) // 16 * 16)


def parse_size(text):
    """Accepts '2560x1440', 'auto', or shorthand like '2K 16:9' / '4k 9:16' / '1K 1:1'."""
    t = text.strip().replace("×", "x").replace("*", "x")
    if t.lower() == "auto":
        return "auto"
    if "x" in t.lower() and ":" not in t:
        w, h = (int(p) for p in t.lower().split("x"))
        return check_size(w, h)
    parts = t.upper().split()
    if len(parts) != 2 or parts[0] not in TIER_LONG_EDGE or ":" not in parts[1]:
        sys.exit(tr("size_bad", s=text))
    rw, rh = (float(p) for p in parts[1].split(":"))
    long_edge = TIER_LONG_EDGE[parts[0]]
    if rw == rh and parts[0] == "1K":
        long_edge = 1024
    if rw >= rh:
        w, h = long_edge, long_edge * rh / rw
    else:
        w, h = long_edge * rw / rh, long_edge
    # scale down proportionally when over the pixel cap (e.g. 4K 1:1 -> 2880x2880)
    if w * h > MAX_PIXELS:
        s = math.sqrt(MAX_PIXELS / (w * h))
        w, h = w * s, h * s
    if w * h < MIN_PIXELS:
        s = math.sqrt(MIN_PIXELS / (w * h))
        w, h = math.ceil(w * s / 16) * 16, math.ceil(h * s / 16) * 16
    return check_size(_snap(w), _snap(h))


def check_size(w, h):
    problems = []
    if w % 16 or h % 16:
        problems.append(tr("size_16"))
    if max(w, h) > MAX_EDGE:
        problems.append(tr("size_edge", n=MAX_EDGE))
    if max(w, h) / min(w, h) > 3:
        problems.append(tr("size_ratio"))
    if not MIN_PIXELS <= w * h <= MAX_PIXELS:
        problems.append(tr("size_px", lo=MIN_PIXELS, hi=MAX_PIXELS, n=w * h))
    if problems:
        sys.exit(tr("size_invalid", s=f"{w}x{h}", p="; ".join(problems)))
    return f"{w}x{h}"


def request(opener, req, timeout, reach="cant_reach"):
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body)["error"]["message"]
        except Exception:
            msg = body[:800]
        hint = tr("hint_minimal") if e.code == 400 and re.search(r"param|argument|unknown|unrecognized|not supported", msg, re.I) else ""
        sys.exit(tr("openai_err", code=e.code, msg=msg) + hint)
    except urllib.error.URLError as e:
        sys.exit(tr(reach, e=e.reason))
    except (ConnectionError, TimeoutError, OSError) as e:  # dropped connection / proxy hiccup / read timeout
        sys.exit(tr(reach, e=f"{type(e).__name__}: {e}"))


# ---- generation requests: phase-aware transport ----
# A generation call goes connect → send → wait (the image is being generated) → read (download).
# Failing in connect / send means OpenAI never got the full request: nothing generated, nothing charged,
# so it's safe to retry. Failing in wait / read means the image was most likely generated and charged,
# but the Images API keeps no copy to fetch again — retrying would charge a second time. Those raise Lost.

CONNECT_RETRIES = 3


class Lost(Exception):
    """The request reached the API but the response never arrived complete (probably charged)."""

    def __init__(self, phase, err):
        super().__init__(f"{phase}: {type(err).__name__}: {err}")
        self.phase, self.err = phase, err


def _proxy_for(host):
    if host in ("127.0.0.1", "localhost", "::1"):
        return None
    p = os.environ.get("GPT_IMAGE_PROXY") or CFG_PROXY or urllib.request.getproxies().get("https")
    return urllib.parse.urlsplit(p if "://" in p else "http://" + p) if p else None


CFG_PROXY = ""  # set by main() / the web server from config.json


def _connection(url, timeout):
    import http.client
    import ssl
    host, port = url.hostname, url.port or (443 if url.scheme == "https" else 80)
    proxy = _proxy_for(host)
    if url.scheme == "https":
        ctx = ssl.create_default_context()
        if proxy:
            conn = http.client.HTTPSConnection(proxy.hostname, proxy.port or 80, timeout=timeout, context=ctx)
            conn.set_tunnel(host, port)
            return conn
        return http.client.HTTPSConnection(host, port, timeout=timeout, context=ctx)
    return http.client.HTTPConnection(host, port, timeout=timeout)


def _post(path, headers, body, timeout, base=None, reach="cant_reach"):
    import http.client
    url = urllib.parse.urlsplit((base or API) + path)
    target = url.path + (f"?{url.query}" if url.query else "")
    for attempt in range(1, CONNECT_RETRIES + 1):
        conn, phase = _connection(url, timeout), "connect"
        try:
            conn.connect()
            phase = "send"
            conn.request("POST", target, body=body, headers={**headers, "Content-Length": str(len(body))})
            phase = "wait"
            resp = conn.getresponse()
            phase = "read"
            chunks = []
            while True:
                b = resp.read(1 << 16)
                if not b:
                    break
                chunks.append(b)
            data, status = b"".join(chunks), resp.status
            break
        except (OSError, http.client.HTTPException) as e:
            if phase in ("connect", "send"):
                if attempt < CONNECT_RETRIES:
                    say(tr("retry_connect", n=attempt, total=CONNECT_RETRIES - 1, e=f"{type(e).__name__}"))
                    time.sleep(2 * attempt)
                    continue
                sys.exit(tr(reach, e=f"{type(e).__name__}: {e}"))
            raise Lost(phase, e)
        finally:
            conn.close()
    if status >= 400:
        text = data.decode("utf-8", "replace")
        code = ""
        try:
            err = json.loads(text)["error"]
            msg, code = err["message"], str(err.get("code") or "")
        except Exception:
            msg = text[:800]
        if base:  # Volcano Engine Ark: no relay hint; explain its content review
            hint = tr("hint_ark_sensitive") if "Sensitive" in code else ""
        else:
            hint = tr("hint_minimal") if status == 400 and re.search(r"param|argument|unknown|unrecognized|not supported", msg, re.I) else ""
        sys.exit(tr("openai_err", code=status, msg=msg) + hint)
    try:
        return json.loads(data.decode("utf-8"))
    except ValueError as e:  # truncated body that still "ended" cleanly
        raise Lost("read", e)


def post_json(opener, key, path, payload, timeout, base=None, reach="cant_reach"):
    body = json.dumps(payload).encode("utf-8")
    return _post(path, {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, body, timeout, base, reach)


def post_multipart(opener, key, path, fields, files, timeout):
    boundary = uuid.uuid4().hex
    chunks = []
    for name, value in fields.items():
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8"))
    for name, fp in files:
        mime = mimetypes.guess_type(fp.name)[0] or "application/octet-stream"
        head = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{fp.name}"\r\nContent-Type: {mime}\r\n\r\n'
        chunks.append(head.encode("utf-8") + fp.read_bytes() + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return _post(path, {"Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={boundary}"},
                 b"".join(chunks), timeout)


# ---- OpenAI-compatible relay services (中转站 / one-api / new-api …) ----

# parameters only the official API understands; some relays reject them with HTTP 400
EXTRA_PARAMS = ("moderation", "output_format", "background")


def compat_params(params, cfg):
    """With "minimal_params": true, send only the basic fields (for relays that reject unknown parameters)."""
    if not cfg.get("minimal_params"):
        return params
    return {k: v for k, v in params.items() if k not in EXTRA_PARAMS}


def image_bytes(item, opener, timeout=300):
    """Image data from one response item: base64 (official API) or a URL (many relays)."""
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    url = item.get("url") or ""
    if url.startswith("data:"):
        return base64.b64decode(url.split(",", 1)[1])
    if url.startswith("http"):
        try:
            with opener.open(urllib.request.Request(url, headers={"User-Agent": "gpt-image-studio"}), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            raise Lost("download", e)
    sys.exit(tr("no_image"))


def probe(opener, key, model, base=None, reach="cant_reach"):
    """Free connection test. Official API: GET /models/{id}. Many relays only implement GET /models,
    so fall back to the list; a relay that answers but doesn't list the model still counts as connected."""
    headers = {"Authorization": f"Bearer {key}"}
    root = base or API
    try:
        with opener.open(urllib.request.Request(f"{root}/models/{model}", headers=headers), timeout=60) as r:
            json.loads(r.read().decode("utf-8"))
            return {"model": model, "listed": True}
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            request(opener, urllib.request.Request(f"{root}/models/{model}", headers=headers), 60, reach)  # exits with the message
    except Exception:
        pass
    info = request(opener, urllib.request.Request(f"{root}/models", headers=headers), 60, reach)
    ids = [m.get("id") for m in (info.get("data") or []) if isinstance(m, dict)]
    return {"model": model, "listed": model in ids}


def relay_balance(opener, key):
    """Balance from a relay (one-api / new-api style) via the legacy billing endpoints the official API dropped:
    GET /dashboard/billing/subscription → hard_limit_usd (quota), GET /dashboard/billing/usage → total_usage (cents).
    Returns {"total", "used", "remaining"} in USD, or None if the service doesn't support it."""
    headers = {"Authorization": f"Bearer {key}"}
    base = API[:-3] if API.endswith("/v1") else API  # these endpoints live at /v1/dashboard/... or /dashboard/...
    for root in (API, base):
        try:
            with opener.open(urllib.request.Request(f"{root}/dashboard/billing/subscription", headers=headers), timeout=20) as r:
                sub = json.loads(r.read().decode("utf-8"))
            total = float(sub.get("hard_limit_usd") or sub.get("system_hard_limit_usd") or 0)
            used = 0.0
            try:
                end = datetime.now().strftime("%Y-%m-%d")
                q = f"{root}/dashboard/billing/usage?start_date=2000-01-01&end_date={end}"  # all-time usage
                with opener.open(urllib.request.Request(q, headers=headers), timeout=20) as r:
                    used = float(json.loads(r.read().decode("utf-8")).get("total_usage") or 0) / 100
            except Exception:
                pass
            if total > 0:
                return {"total": round(total, 4), "used": round(used, 4), "remaining": round(total - used, 4)}
        except Exception:
            continue
    return None


def estimate_cost(out_dir, params, cfg, has_refs):
    """Best guess for a call that was billed but never came back: per-image price if set, otherwise the
    average of earlier successful runs with the same size / quality / references. None if no history."""
    n = int(params.get("n") or 1)
    per_image = float(((cfg.get("rates") or {}).get("per_image")) or 0)
    if per_image > 0:
        return round(per_image * n, 5)
    same = []
    for f in Path(out_dir).glob("*.json"):
        try:
            m = json.loads(f.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        p = m.get("params") or {}
        if (m.get("status") != "failed" and m.get("cost_usd") and m.get("files") and p.get("size") == params.get("size")
                and p.get("quality") == params.get("quality") and bool(m.get("refs")) == bool(has_refs)):
            same.append(m["cost_usd"] / len(m["files"]))
    return round(sum(same) / len(same) * n, 5) if same else None


def record_lost(out_dir, stamp, name, endpoint, params, refs, err, secs, cfg, extra=None):
    """Write the "lost" record and return the message to show."""
    est = estimate_cost(out_dir, params, cfg, bool(refs))
    msg = tr("lost", phase=err.phase, e=f"{type(err.err).__name__}",
             c=fmt_cost(est, cfg) if est is not None else tr("lost_unknown"))
    write_failed(out_dir, stamp, name, endpoint, params, [str(p) for p in refs], msg, secs,
                 charged=True, cost=est or 0, extra={"lost_phase": err.phase, **(extra or {})})
    return msg


def write_failed(out_dir, stamp, name, endpoint, params, refs, error, secs, charged=False, cost=0, extra=None):
    """Keep a record for failures too (no image) so the web UI can show them under "Failed".
    charged=True marks a "lost" result: generated (and billed) but never received; cost is an estimate."""
    meta = {"time": stamp, "endpoint": endpoint, "seconds": round(secs, 1), "params": params,
            "refs": refs, "status": "failed", "error": error, "cost_usd": cost or 0, "files": [], **(extra or {})}
    if charged:
        meta["charged"] = True
    (Path(out_dir) / f"{stamp}_{name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


@contextlib.contextmanager
def running_marker(out_dir, stamp, name, params, n_refs, source):
    """While generating, leave a marker in out_dir/.running/; the web UI polls it to show progress."""
    d = Path(out_dir) / ".running"
    d.mkdir(parents=True, exist_ok=True)
    marker = d / f"{stamp}_{uuid.uuid4().hex[:6]}.json"
    info = {"started": time.time(), "name": name, "source": source, "refs": n_refs,
            "size": params["size"], "quality": params.get("quality"), "model": params["model"], "prompt": params["prompt"]}
    marker.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    try:
        yield
    finally:
        marker.unlink(missing_ok=True)


# ---- Volcano Engine Ark (ByteDance Seedream) ----
# One image per call for the 5.x models, so n images = n calls, run a few at a time.
# Reference images are sent inline as data URLs; results come back as base64 (Ark's URLs expire after 24 h).

ARK_PARALLEL = 4
ARK_FIELDS = {"provider": "ark", "currency": "CNY"}


def ark_call(opener, key, base, payload, timeout):
    return post_json(opener, key, "/images/generations", payload, timeout, base=base, reach="cant_reach_ark")


def ark_run(opener, key, base, payload, n, timeout):
    """Make n calls. Returns (images, usage, errors, lost): successful data items, summed usage,
    error messages, and Lost exceptions (calls that were probably charged but never came back)."""
    results = [None] * n

    def one(i):
        try:
            results[i] = ("ok", ark_call(opener, key, base, payload, timeout))
        except Lost as e:
            results[i] = ("lost", e)
        except SystemExit as e:
            results[i] = ("err", str(e.code))
        except Exception as e:  # noqa: BLE001 — report anything else as this call's error
            results[i] = ("err", f"{type(e).__name__}: {e}")

    if n == 1:
        one(0)
    else:
        threads = []
        for i in range(n):
            while sum(t.is_alive() for t in threads) >= ARK_PARALLEL:
                time.sleep(0.2)
            th = threading.Thread(target=one, args=(i,), daemon=True)
            th.start()
            threads.append(th)
        for th in threads:
            th.join()
    images, usage, errors, lost = [], {}, [], []
    for kind, v in results:
        if kind == "ok":
            for item in v.get("data") or []:
                if item.get("error"):
                    errors.append(item["error"].get("message") or str(item["error"]))
                elif item.get("b64_json") or item.get("url"):
                    images.append(item)
            for k, x in (v.get("usage") or {}).items():
                if isinstance(x, (int, float)):
                    usage[k] = usage.get(k, 0) + x
        elif kind == "lost":
            lost.append(v)
        else:
            errors.append(v)
    return images, usage, errors, lost


def ark_params(model, prompt, size_text, n, fmt, background=None, optimize=None):
    """Validated request parameters for the record (exits with a message when the size doesn't fit the model)."""
    try:
        size = providers.ark_size(size_text, model)
    except providers.ProviderError as e:
        sys.exit(provider_msg(e))
    params = {"model": model, "prompt": prompt, "size": size, "n": int(n or 1), "output_format": fmt}
    if background and background != "auto":
        params["background"] = background
    if optimize:
        params["optimize"] = optimize
    params["output_format"] = providers.ark_output_format(params)
    return params


def run_ark(cfg, opener, params, refs, out_dir, stamp, name, source, timeout, mask=None):
    """Generate with Seedream and save the images + JSON record. Returns the record;
    exits with a message on failure (a failed record is written for the web gallery too)."""
    endpoint = "/images/generations"
    ref_strs = [str(p) for p in refs]
    if mask:
        sys.exit(tr("ark_no_mask"))
    key = load_ark_key(cfg)
    try:
        payload = providers.ark_payload(params, [providers.ref_data_url(p) for p in refs], cfg)
    except providers.ProviderError as e:
        sys.exit(provider_msg(e))
    n, model = int(params.get("n") or 1), params["model"]
    t0 = time.time()
    with running_marker(out_dir, stamp, name, params, len(refs), source):
        images, usage, errors, lost = ark_run(opener, key, ark_base(cfg), payload, n, timeout)
    secs = time.time() - t0
    # a lost call was generated (and billed) but never arrived; Ark's price is fixed per size, so it's known
    lost_cost = providers.ark_cost(model, [params["size"]] * len(lost), len(refs), cfg, calls=len(lost)) if lost else 0
    lost_msg = tr("lost", phase=lost[0].phase, e=type(lost[0].err).__name__, c=fmt_cny(lost_cost)) if lost else ""
    if not images:
        if lost:
            write_failed(out_dir, stamp, name, endpoint, params, ref_strs, lost_msg, secs, charged=True,
                         extra={**ARK_FIELDS, "cost_cny": lost_cost, "lost_phase": lost[0].phase})
            sys.exit(lost_msg)
        msg = errors[0] if errors else tr("no_image")
        write_failed(out_dir, stamp, name, endpoint, params, ref_strs, msg, secs, extra={**ARK_FIELDS, "cost_cny": 0})
        sys.exit(msg)
    ext = params["output_format"]
    saved, sizes = [], []
    for i, item in enumerate(images, 1):
        suffix = f"_{i}" if len(images) > 1 else ""
        path = Path(out_dir) / f"{stamp}_{name}{suffix}.{ext}"
        try:
            path.write_bytes(image_bytes(item, opener, timeout))
        except Lost as e:  # only for URL responses; ours are base64
            lost.append(e)
            continue
        saved.append(str(path))
        sizes.append(item.get("size") or params["size"])
    if not saved:
        write_failed(out_dir, stamp, name, endpoint, params, ref_strs, lost_msg or tr("no_image"), secs, charged=True,
                     extra={**ARK_FIELDS, "cost_cny": lost_cost})
        sys.exit(lost_msg or tr("no_image"))
    cost = round(providers.ark_cost(model, sizes, len(refs), cfg, calls=len(saved)) + lost_cost, 4)
    meta = {"time": stamp, "endpoint": endpoint, "seconds": round(secs, 1), "params": params, "refs": ref_strs,
            "mask": None, "usage": usage or None, "cost_usd": 0, "cost_cny": cost, **ARK_FIELDS, "files": saved}
    if errors or lost:
        meta["partial_error"] = tr("ark_partial", ok=len(saved), n=n, e="; ".join(errors[:2]) or lost_msg)
    if lost:
        meta["charged_lost"] = len(lost)
    (Path(out_dir) / f"{stamp}_{name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def main_ark(a, cfg, opener, prompt):
    if a.mask:
        sys.exit(tr("ark_no_mask"))
    refs = [Path(p) for p in a.ref]
    for p in refs:
        if not p.exists():
            sys.exit(tr("file_missing", p=p))
    params = ark_params(a.model, prompt, a.size, a.n, a.format, a.background, a.optimize)
    if a.dry_run:
        try:
            payload = providers.ark_payload(params, [f"<data url: {p.name}>" for p in refs], cfg)
        except providers.ProviderError as e:
            sys.exit(provider_msg(e))
        if JSON_MODE:
            return emit({"ok": True, "action": "dry_run", "endpoint": ark_base(cfg) + "/images/generations",
                         "refs": [str(p) for p in refs], "params": params, "request": payload})
        shown = {k: (v[:80] + "…" if k == "prompt" and len(v) > 80 else v) for k, v in payload.items()}
        say(tr("plan", ep=ark_base(cfg) + "/images/generations", n=len(refs), params=json.dumps(shown, ensure_ascii=False)))
        return
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    meta = run_ark(cfg, opener, params, refs, out_dir, stamp, a.name, "agent", a.timeout)
    s = spend_summary(out_dir)
    if JSON_MODE:
        return emit({"ok": True, "action": "generate", "files": meta["files"], "size": params["size"], "quality": None,
                     "model": a.model, "provider": "ark", "seconds": meta["seconds"], "cost_usd": None, "cost_cny": meta["cost_cny"],
                     "currency": "CNY", "fx": fmt_cny(meta["cost_cny"]), "today_usd": s["today"], "month_usd": s["month"],
                     "today_cny": round(s["cny_today"], 4), "month_cny": round(s["cny_month"], 4),
                     "warning": meta.get("partial_error"), "record": str(out_dir / f"{stamp}_{a.name}.json")})
    print(tr("done_ark", s=meta["seconds"], size=params["size"], m=providers.ark_label(a.model)))
    for p in meta["files"]:
        print(tr("saved", p=p))
    if meta.get("partial_error"):
        print(meta["partial_error"])
    print(tr("cost", c=fmt_cny(meta["cost_cny"])))
    print(tr("cost_sum", today=fmt_spend(s["today"], s["cny_today"], cfg), n=s["count_today"],
             month=fmt_spend(s["month"], s["cny_month"], cfg)))


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description="Generate images with OpenAI GPT Image")
    ap.add_argument("--prompt", help="prompt text (use --prompt-file for long prompts)")
    ap.add_argument("--prompt-file", help="UTF-8 text file containing the prompt")
    ap.add_argument("--model", default=cfg.get("model", "gpt-image-2.6-sunburst"))
    ap.add_argument("--size", default=cfg.get("size", "2K 16:9"), help="2560x1440 / '2K 16:9' / auto")
    ap.add_argument("--quality", default=cfg.get("quality", "high"), help="low / medium / high / xhigh / max / auto (GPT only)")
    ap.add_argument("--n", type=int, default=1, help="number of images")
    ap.add_argument("--ref", action="append", default=[], help="reference image path, repeatable (GPT: up to 16, Seedream: up to 10)")
    ap.add_argument("--mask", help="inpainting mask PNG (transparent = area to repaint)")
    ap.add_argument("--format", default=cfg.get("format", "png"), choices=["png", "jpeg", "webp"])
    ap.add_argument("--moderation", default=cfg.get("moderation", "auto"), choices=["auto", "low"])
    ap.add_argument("--background", choices=["auto", "opaque", "transparent"])
    ap.add_argument("--optimize", choices=["standard", "fast"],
                    help="Seedream only: how Volcano Engine rewrites the prompt before generating (fast: 5.0 Pro / 4.0)")
    ap.add_argument("--out-dir", default=cfg.get("out_dir") or str(Path.home() / "Pictures" / "gpt-image"))
    ap.add_argument("--name", default="img", help="file name prefix")
    ap.add_argument("--timeout", type=int, default=900, help="seconds; 4K / max take longer")
    ap.add_argument("--dry-run", action="store_true", help="print the request without calling the API")
    ap.add_argument("--check", action="store_true", help="test key and network only (free)")
    ap.add_argument("--json", action="store_true",
                    help="print a single JSON line (for tools / agent integrations; see docs/INTEGRATIONS.md)")
    a = ap.parse_args()
    global JSON_MODE
    JSON_MODE = a.json

    opener = build_opener(cfg)

    if a.check:
        if providers.is_ark(a.model):
            r = probe(opener, load_ark_key(cfg), a.model, base=ark_base(cfg), reach="cant_reach_ark")
        else:
            r = probe(opener, load_key(cfg), a.model)
        if JSON_MODE:
            return emit({"ok": True, "action": "check", **r})
        print(tr("check_ok" if r["listed"] else "check_ok_unlisted", m=a.model))
        return

    if a.prompt_file:
        prompt = Path(a.prompt_file).read_text(encoding="utf-8").strip()
    elif a.prompt:
        prompt = a.prompt.strip()
    else:
        sys.exit(tr("need_prompt"))

    if providers.is_ark(a.model):
        return main_ark(a, cfg, opener, prompt)

    size = parse_size(a.size)
    refs = [Path(p) for p in a.ref]
    for p in refs + ([Path(a.mask)] if a.mask else []):
        if not p.exists():
            sys.exit(tr("file_missing", p=p))

    params = {"model": a.model, "prompt": prompt, "size": size, "quality": a.quality, "n": a.n, "output_format": a.format}
    if a.background:
        params["background"] = a.background
    endpoint = "/images/edits" if refs else "/images/generations"
    if not refs:
        params["moderation"] = a.moderation
    params = compat_params(params, cfg)

    if a.dry_run and JSON_MODE:
        return emit({"ok": True, "action": "dry_run", "endpoint": endpoint, "refs": [str(p) for p in refs], "params": params})
    shown = {k: (v if k != "prompt" else (v[:80] + "…" if len(v) > 80 else v)) for k, v in params.items()}
    say(tr("plan", ep=endpoint, n=len(refs), params=json.dumps(shown, ensure_ascii=False)))
    if a.dry_run:
        return
    key = load_key(cfg)

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    t0 = time.time()
    try:
        with running_marker(out_dir, stamp, a.name, params, len(refs), source="agent"):
            if refs:
                fields = {k: str(v) for k, v in params.items()}
                files = [("image[]", p) for p in refs] + ([("mask", Path(a.mask))] if a.mask else [])
                resp = post_multipart(opener, key, endpoint, fields, files, a.timeout)
            else:
                resp = post_json(opener, key, endpoint, params, a.timeout)
    except SystemExit as e:
        write_failed(out_dir, stamp, a.name, endpoint, params, [str(p) for p in refs], str(e), time.time() - t0)
        raise
    except Lost as e:
        sys.exit(record_lost(out_dir, stamp, a.name, endpoint, params, refs, e, time.time() - t0, cfg))
    secs = time.time() - t0
    saved = []
    data = resp.get("data") or []
    if not data:
        write_failed(out_dir, stamp, a.name, endpoint, params, [str(p) for p in refs], tr("no_image"), secs)
        sys.exit(tr("no_image"))
    for i, item in enumerate(data, 1):
        suffix = f"_{i}" if len(data) > 1 else ""
        path = out_dir / f"{stamp}_{a.name}{suffix}.{a.format}"
        try:
            path.write_bytes(image_bytes(item, opener, a.timeout))
        except Lost as e:
            urls = [d.get("url") for d in data if d.get("url")]
            sys.exit(record_lost(out_dir, stamp, a.name, endpoint, params, refs, e, secs, cfg, {"urls": urls}))
        saved.append(str(path))

    cost = calc_cost(resp.get("usage"), cfg, len(saved))
    meta = {
        "time": stamp, "endpoint": endpoint, "seconds": round(secs, 1),
        "params": params, "refs": [str(p) for p in refs], "mask": a.mask,
        "usage": resp.get("usage"), "cost_usd": cost, "files": saved,
    }
    (out_dir / f"{stamp}_{a.name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    s = spend_summary(out_dir)
    if JSON_MODE:
        return emit({"ok": True, "action": "generate", "files": saved, "size": size, "quality": a.quality,
                     "model": a.model, "seconds": round(secs, 1), "cost_usd": cost,
                     "fx": fmt_cost(cost, cfg) if cost is not None else None,
                     "today_usd": s["today"], "month_usd": s["month"], "today_cny": round(s["cny_today"], 4),
                     "month_cny": round(s["cny_month"], 4), "record": str(out_dir / f"{stamp}_{a.name}.json")})
    print(tr("done", s=secs, size=size, q=a.quality))
    for p in saved:
        print(tr("saved", p=p))
    if cost is not None:
        print(tr("cost", c=fmt_cost(cost, cfg)))
        print(tr("cost_sum", today=fmt_spend(s["today"], s["cny_today"], cfg), n=s["count_today"],
                 month=fmt_spend(s["month"], s["cny_month"], cfg)))
    if resp.get("usage"):
        print(tr("usage", u=json.dumps(resp["usage"], ensure_ascii=False)))


# ---- output: human-readable text, or a single JSON line with --json ----
JSON_MODE = False


def say(text):
    if not JSON_MODE:
        print(text)


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except SystemExit as e:
        # all error paths call sys.exit("message"); with --json wrap it as JSON, exit code stays 1
        if JSON_MODE and isinstance(e.code, str):
            emit({"ok": False, "error": e.code})
            sys.exit(1)
        raise
