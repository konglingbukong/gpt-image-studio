"""Image providers besides OpenAI. Pure helpers (no network): model specs, size rules, request bodies, prices.

Volcano Engine Ark (火山方舟) / BytePlus ModelArk — ByteDance Seedream models.
  POST {base}/images/generations, JSON body, Bearer API key. Reference images go in the `image` field
  as data URLs (there is no /images/edits endpoint), one image per call for the 5.x models.
  Docs: https://ark.volcengine.com/region:cn-beijing/docs/image-generation-api
  Prices (CNY): https://docs.volcengine.com/docs/ark/model-pricing — checked 2026-12; override with
  "ark_prices" in config.json if they change.
The web UI's browser mode has a JavaScript copy of these tables in web/backend.js (BB.ark): keep them in sync.
"""
import base64
import math
import mimetypes
from pathlib import Path

ARK_URL = "https://ark.cn-beijing.volces.com/api/v3"          # China (火山方舟): doubao-seedream-…
ARK_URL_INTL = "https://ark.ap-southeast.bytepluses.com/api/v3"  # international (BytePlus ModelArk): dola-seedream-…

ARK_MIN_PX = 921_600            # 1280x720
ARK_MAX_RATIO = 16              # aspect ratio between 1/16 and 16
ARK_MAX_REF_BYTES = 30 * 1024 * 1024

# family → what the model accepts. Keys are matched inside the model id, e.g. doubao-seedream-5-5-261028.
ARK_MODELS = {
    "seedream-5-5": {"label": "Seedream 5.5", "max_px": 8_294_400, "refs": 10, "formats": ("png", "jpeg"),
                     "transparent": True, "optimize": ("standard",)},
    "seedream-5-0-pro": {"label": "Seedream 5.0 Pro", "max_px": 4_624_220, "refs": 10, "formats": ("png", "jpeg"),
                         "transparent": False, "optimize": ("standard", "fast")},
    "seedream-5-0-flash": {"label": "Seedream 5.0 Flash", "max_px": 4_624_220, "refs": 10, "formats": ("png", "jpeg"),
                           "transparent": False, "optimize": ("standard",)},
    "seedream-4-0": {"label": "Seedream 4.0", "max_px": 16_777_216, "refs": 14, "formats": (),  # 4.0: always jpeg
                     "transparent": False, "optimize": ("standard", "fast")},
}

# Model ids offered in the menus (China region). International ids use the "dola-" prefix.
ARK_MODEL_IDS = ["doubao-seedream-5-5-261028", "doubao-seedream-5-0-pro-260628",
                 "doubao-seedream-5-0-flash-260915", "doubao-seedream-4-0-20260415"]

# Size tiers → target pixel area. Ark's own mapping for 16:9 is 1K 1424x800, 1.5K 2048x1152, 2K 2816x1584;
# 4K is the 3840x2160 cap. Other ratios keep the same area.
ARK_TIER_AREA = {"1K": 1424 * 800, "1.5K": 2048 * 1152, "2K": 2816 * 1584, "4K": 3840 * 2160}

# CNY per image. out = [[max pixels (None = no limit), price], …] by the generated image's pixel count.
# in = per reference image; free_in = how many reference images per call are free.
ARK_PRICES = {
    "seedream-5-5": {"in": 0.05, "free_in": 0, "out": [[2_610_000, 0.13], [4_630_000, 0.23], [8_300_000, 0.52]]},
    "seedream-5-0-pro": {"in": 0.02, "free_in": 1, "out": [[2_610_000, 0.30], [None, 0.60]]},
    "seedream-5-0-flash": {"in": 0, "free_in": 0, "out": [[None, 0.12]]},
    "seedream-4-0": {"in": 0, "free_in": 0, "out": [[None, 0.20]]},
}


class ProviderError(ValueError):
    """Bad input for this provider; the message key is for messages.tr()."""

    def __init__(self, key, **kw):
        super().__init__(key)
        self.key, self.kw = key, kw


def ark_family(model):
    """'doubao-seedream-5-5-261028' → 'seedream-5-5'; None for anything that isn't a Seedream model."""
    m = (model or "").lower().replace(".", "-")
    for fam in sorted(ARK_MODELS, key=len, reverse=True):
        if fam in m:
            return fam
    return None


def is_ark(model):
    return ark_family(model) is not None


def ark_spec(model):
    return ARK_MODELS[ark_family(model)]


def ark_label(model):
    fam = ark_family(model)
    return ARK_MODELS[fam]["label"] if fam else model


def _snap(v):
    return max(16, int(v) // 16 * 16)


def ark_size(text, model):
    """'2K 9:16' / '1.5K 1:1' / '4K 16:9' / '2160x3840' / 'auto' → 'WxH' inside this model's limits."""
    spec = ark_spec(model)
    t = (text or "").strip().replace("×", "x").replace("*", "x")
    if not t or t.lower() == "auto":
        t = "2K 1:1"
    if "x" in t.lower() and ":" not in t:
        try:
            w, h = (int(p) for p in t.lower().split("x"))
        except ValueError:
            raise ProviderError("size_bad", s=text)
        return _check(w, h, spec, model)
    parts = t.upper().split()
    if len(parts) != 2 or parts[0] not in ARK_TIER_AREA or ":" not in parts[1]:
        raise ProviderError("ark_size_bad", s=text)
    try:
        rw, rh = (float(p) for p in parts[1].split(":"))
    except ValueError:
        raise ProviderError("ark_size_bad", s=text)
    if rw <= 0 or rh <= 0:
        raise ProviderError("ark_size_bad", s=text)
    area = ARK_TIER_AREA[parts[0]]
    if area > spec["max_px"]:
        raise ProviderError("ark_tier_max", m=spec["label"], t=parts[0])
    w, h = math.sqrt(area * rw / rh), math.sqrt(area * rh / rw)
    w, h = _snap(w), _snap(h)
    if max(w, h) > ARK_MAX_RATIO * min(w, h):  # rounding the short side down can push past 16:1
        w, h = (min(w, ARK_MAX_RATIO * h), h) if w > h else (w, min(h, ARK_MAX_RATIO * w))
    if w * h < ARK_MIN_PX:  # very wide ratios at 1K: grow back above the minimum
        s = math.sqrt(ARK_MIN_PX / (w * h))
        w, h = math.ceil(w * s / 16) * 16, math.ceil(h * s / 16) * 16
    return _check(w, h, spec, model)


def _check(w, h, spec, model):
    problems = []
    if w <= 0 or h <= 0 or max(w, h) / min(w, h) > ARK_MAX_RATIO:
        problems.append(("ark_ratio", {}))
    elif not ARK_MIN_PX <= w * h <= spec["max_px"]:
        problems.append(("size_px", {"lo": ARK_MIN_PX, "hi": spec["max_px"], "n": w * h}))
    if problems:
        key, kw = problems[0]
        raise ProviderError("ark_size_invalid", s=f"{w}x{h}", m=spec["label"], why=(key, kw))
    return f"{w}x{h}"


def ref_data_url(path):
    """Local reference image → data URL for the `image` field."""
    p = Path(path)
    size = p.stat().st_size
    if size > ARK_MAX_REF_BYTES:
        raise ProviderError("ark_ref_big", p=p.name, mb=round(size / 1048576, 1))
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"


def ark_payload(params, ref_urls, cfg):
    """Request body for one call. params: model, prompt, size (WxH), output_format, background, optimize."""
    model = params["model"]
    spec = ark_spec(model)
    if len(ref_urls) > spec["refs"]:
        raise ProviderError("ark_refs_max", m=spec["label"], n=spec["refs"])
    body = {"model": model, "prompt": params["prompt"], "size": params["size"],
            "response_format": "b64_json", "watermark": bool(cfg.get("ark_watermark", False))}
    bg = params.get("background")
    if bg == "transparent" and not spec["transparent"]:
        raise ProviderError("ark_no_transparent", m=spec["label"])
    if spec["formats"]:
        fmt = params.get("output_format")
        if bg == "transparent" or fmt not in spec["formats"]:
            fmt = "png"
        body["output_format"] = fmt
        if bg in ("transparent", "opaque"):
            body["background"] = bg
    mode = params.get("optimize") or cfg.get("ark_optimize") or "standard"
    if mode in spec["optimize"] and mode != "standard":
        body["optimize_prompt_options"] = {"mode": mode}
    if ref_urls:
        body["image"] = ref_urls[0] if len(ref_urls) == 1 else list(ref_urls)
    if ark_family(model) == "seedream-4-0":
        body["sequential_image_generation"] = "disabled"
    return body


def ark_output_format(params):
    """File extension actually produced (what ark_payload asks for; 4.0 always returns jpeg)."""
    spec = ark_spec(params["model"])
    if not spec["formats"]:
        return "jpeg"
    fmt = params.get("output_format")
    return "png" if params.get("background") == "transparent" or fmt not in spec["formats"] else fmt


def _prices(model, cfg):
    fam = ark_family(model)
    return {**ARK_PRICES[fam], **((cfg.get("ark_prices") or {}).get(fam) or {})}


def ark_image_price(model, size, cfg):
    """CNY for one generated image of size 'WxH'."""
    w, h = (int(v) for v in str(size).lower().split("x"))
    px = w * h
    for limit, price in _prices(model, cfg)["out"]:
        if limit is None or px <= limit:
            return float(price)
    return float(_prices(model, cfg)["out"][-1][1])


def ark_cost(model, sizes, n_refs, cfg, calls=1):
    """CNY for `calls` requests that produced images of `sizes`, each sending n_refs reference images."""
    pr = _prices(model, cfg)
    inputs = max(0, int(n_refs) - int(pr.get("free_in") or 0)) * float(pr.get("in") or 0) * calls
    return round(sum(ark_image_price(model, s, cfg) for s in sizes) + inputs, 4)
