---
name: gpt-image
description: Generate images with the official OpenAI Images API or ByteDance Seedream (Volcano Engine Ark / 火山方舟, official API) using the user's own API key — text-to-image, reference images, mask inpainting; 1K/2K/4K at any aspect ratio, quality low…max; saves locally and reports the cost of every run. Use when the user asks to generate / draw / create an image, poster, cover, portrait, character sheet or scene, or gives specs like 2K, 4K, 16:9, high, max. 用用户自己的 OpenAI key 或火山方舟 key（即梦 / Seedream）出图（出图 / 生图 / 画一张 / 海报 / 封面 / 定妆照 / 四视图 / 场景图）。 Also use for “sync my balance” / “同步余额” with the studio MCP.
---

# gpt-image: generate images with the official API

Costs are charged to the user's own OpenAI API balance. The scripts use only the Python standard library — nothing to install.

**Read local rules first:** if `rules.local.md` exists in this folder, read it before anything else. It holds this machine's user preferences (default specs, prompt habits, environment notes) and overrides this file where they conflict. Reply to the user in their own language.

`<skill folder>` below means the folder containing this SKILL.md.

## How to call it

Always write the prompt to a UTF-8 text file first and pass it with `--prompt-file` — long non-ASCII prompts on the command line get mangled by shells.

```
python <skill folder>/scripts/gen.py --prompt-file <p.txt> --size "2K 16:9" --quality high --name <short-name>
```

**If `python` isn't found** (some agent sandboxes don't have the full PATH), try `python3`, then `py -3`, then the full path — on Windows usually `%LOCALAPPDATA%\Programs\Python\Python3xx\python.exe`. If `rules.local.md` gives this machine's full command, use it as-is.

| Option | Values | Default |
|---|---|---|
| `--size` | exact `2560x1440`; `1K`/`2K`/`4K` + ratio (e.g. `"2K 9:16"`); or `auto` | `2K 16:9` |
| `--quality` | `low` `medium` `high` `xhigh` `max` `auto` | `high` |
| `--model` | GPT Image 2.6 or 2.5 (Sunburst / Flare), `gpt-image-2`, `gpt-image-2-2026-04-21`, or a Seedream model (see below) | `gpt-image-2.6-sunburst` |
| `--ref` | reference image path, repeatable (up to 16); uses the edits endpoint | none |
| `--mask` | PNG mask, transparent = area to repaint; use with `--ref` | none |
| `--n` | number of images | 1 |
| `--moderation` | `auto`; switch to `low` if normal content gets blocked | auto |
| `--out-dir` | output folder | `out_dir` in `config.json`, default `~/Pictures/gpt-image` |
| `--dry-run` / `--check` | print the request / test key + network — both free | |
| `--json` | print one JSON line instead of text (for tools; see docs/INTEGRATIONS.md) | |

Size limits: sides are multiples of 16, long side ≤ 3840, aspect ratio ≤ 3:1, total pixels between 655,360 and 8,294,400. Shorthand is converted automatically, e.g. `4K 1:1` → 2880x2880, `2K 9:16` → 1440x2560.

Each image is saved next to a `.json` record with the prompt, parameters, timing, usage and cost, so it can be reproduced later.

**Always tell the user what it cost.** The script ends with "Cost" and "Today / This month" lines — relay them. Cost = the usage OpenAI returns × `rates` in `config.json` (USD per 1M tokens); update `rates` if OpenAI changes prices.

Show the user the image afterwards, using whatever your environment offers for sending files or displaying images.

**Default spending rules** (unless `rules.local.md` says otherwise): with no spec requested, use 2K + high; when the user gives a spec, follow it — don't upgrade on your own; for several images, or 4K / xhigh / max, tell the user the rough cost first.

## Seedream (ByteDance, via Volcano Engine Ark)

Picking a Seedream model with `--model` sends the request to Volcano Engine Ark (火山方舟) directly — the official API, not a relay. It needs its own key: `ARK_API_KEY` environment variable, `"ark_api_key"` in `config.json`, or Settings → API in the web page. Costs are in **CNY**, charged to the user's Volcano Engine account, and counted separately from USD spending.

| Model id | Name | Largest size | Refs | Price per image (CNY) |
|---|---|---|---|---|
| `doubao-seedream-5-5-261028` | Seedream 5.5 | 4K (8.29 MP) | 10 | 0.13 ≤2.6 MP · 0.23 ≤4.6 MP · 0.52 ≤8.3 MP, +0.05 per ref |
| `doubao-seedream-5-0-pro-260628` | Seedream 5.0 Pro | 2K (4.62 MP) | 10 | 0.30 ≤2.6 MP · 0.60 above, +0.02 per ref after the first |
| `doubao-seedream-5-0-flash-260915` | Seedream 5.0 Flash | 2K | 10 | 0.12 |
| `doubao-seedream-4-0-20260415` | Seedream 4.0 | 4K | 14 | 0.20 (always JPEG) |

- `--size`: tiers `1K` `1.5K` `2K` `4K` + ratio (`"4K 9:16"` → 2160x3840) or exact `WxH`; total pixels from 921,600 up to the model's limit, ratio up to 16:1. No `--quality` for Seedream (it's ignored).
- `--background transparent` works on 5.5 only. `--mask` isn't supported — describe the change in the prompt (marks drawn on a reference image work).
- `--optimize fast` (5.0 Pro and 4.0) rewrites the prompt more lightly and faster; the default `standard` lets the model expand the prompt.
- No watermark by default (`"ark_watermark": true` turns Volcano Engine's AI watermark on).
- International accounts (BytePlus ModelArk): set `"ark_api_url": "https://ark.ap-southeast.bytepluses.com/api/v3"` and use the `dola-seedream-…` model ids.
- The Ark key can't read the account balance: the user calibrates it once in the web page (Settings → Balance → Volcano Engine) and records top-ups; the tool subtracts its own spending.
- Content review blocks some images with `OutputImageSensitiveContentDetected`; blocked images aren't charged. Rephrase and retry.

## Web workbench (optional)

`web/server.py` is a local web page at http://127.0.0.1:8765 (this computer only). The user starts it with `start.bat` (Windows) or `start.sh` (macOS / Linux) in this folder. The page and the script share one output folder:
- While you generate, the script writes a marker into `<out_dir>/.running/`. The page polls it every 2 s and shows "<name> is generating" (name = `config.agent_name`) with a timer, then the result. So when the user says they're watching the page, just call `gen.py` as usual.
- **Don't change `--out-dir`** — the page only watches `out_dir` from `config.json`, so images saved elsewhere won't show up.
- The page's Settings read and write `config.json`, which the script also reads, so defaults the user changes there apply to your runs too.

The same page can be hosted on GitHub Pages: on a computer running the local service it connects to it automatically; elsewhere it runs in browser mode (key and images stay in that browser).

**Balance.** When the user says **“同步余额”** or **“sync my balance”**, call the MCP tool `sync_balance({})`. Follow its instructions using the user's signed-in browser and submit the fresh official observation. Report the amount and time after the tool returns `synced`. A sign-in or browser permission prompt is for the user to complete. For an estimate between syncs, use `get_spending` or read `balance` from the local workbench's `/api/status`. The workbench subtracts subsequent spending from the recorded balance, using the organization Costs API when an admin key is configured.

## Troubleshooting

- `Can't reach OpenAI`: usually the network. If a proxy is needed, set `"proxy": "http://127.0.0.1:PORT"` in `config.json`.
- `No API key found`: add it in the web page under Settings → API, put `api_key` in `config.json`, or set `OPENAI_API_KEY`.
- `OpenAI error 400`: read which parameter it complains about — usually an invalid size or a wrong model name.
- Blocked by moderation: if the content is fine, retry with `--moderation low` (the edits endpoint doesn't take this option).
- Relay service (OpenAI-compatible proxy such as one-api / new-api): set `api_url` to the relay's address and `api_key` to its key; use the relay's model name with `--model`. If it rejects parameters with HTTP 400, set `"minimal_params": true`. Image URLs in responses and per-image pricing (`"rates": {"per_image": …}`) are supported; with relays that expose the legacy billing endpoints the real balance is read automatically.
- `No Volcano Engine Ark API key found`: set `ARK_API_KEY`, or add it in the web page under Settings → API (Seedream).
- Seedream model shows "service paused" / `ModelNotOpen` in the Volcano Engine console: the user must activate the model and top up the account there.
- Messages are in English by default; `"lang": "zh"` in `config.json` switches them to Chinese.
