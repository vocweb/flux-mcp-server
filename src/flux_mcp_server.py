"""
Flux MCP Server — supports two modes:
  - stdio (default): for local Claude Code on the same machine
  - http  (SERVER_MODE=http): for remote clients + Web UI

Environment variables:
  MFLUX_BIN    : path to mflux-generate (default: mflux-generate)
  SERVER_MODE  : "stdio" or "http" (default: stdio)
  HOST         : bind address for HTTP mode (default: 0.0.0.0)
  PORT         : port for HTTP mode (default: 8765)
  HOST_IP      : IP shown in download URLs (default: 127.0.0.1)
"""

import asyncio
import uuid
import sys
import os
import json
from pathlib import Path
from mcp.server import Server
from mcp import types

OUTPUT_DIR = Path.home() / "Pictures" / "mflux-output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

MFLUX_BIN   = os.path.expanduser(os.environ.get("MFLUX_BIN", "mflux-generate"))
SERVER_MODE = os.environ.get("SERVER_MODE", "stdio")
HOST        = os.environ.get("HOST", "0.0.0.0")
PORT        = int(os.environ.get("PORT", "8765"))
HOST_IP     = os.environ.get("HOST_IP", "127.0.0.1")

app = Server("flux-image-gen")

# ──────────────────────────────────────────────
# Core generate logic (shared by the MCP tool and the Web API)
# ──────────────────────────────────────────────
async def do_generate(prompt, model, width, height, steps, seed, quantize, guidance):
    filename    = f"{model}_{uuid.uuid4().hex[:8]}.png"
    output_path = OUTPUT_DIR / filename

    cmd = [
        MFLUX_BIN,
        "--model",  model,
        "--prompt", prompt,
        "--steps",  str(steps),
        "--width",  str(width),
        "--height", str(height),
        "--output", str(output_path),
    ]
    if model == "dev":
        cmd += ["--guidance", str(guidance)]
    if seed is not None:
        cmd += ["--seed", str(seed)]
    if quantize is not None:
        cmd += ["-q", str(quantize)]

    print(f"[flux-mcp] cmd: {' '.join(cmd)}", file=sys.stderr)

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=2700)

    if proc.returncode != 0:
        raise RuntimeError(stderr_bytes.decode(errors="replace"))

    return filename, output_path


# ──────────────────────────────────────────────
# MCP Tools
# ──────────────────────────────────────────────
@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="generate_image",
            description=(
                "Generate an image using FLUX.1 via MFLUX on Apple Silicon. "
                "Model: 'schnell' (fast, 4 steps) or 'dev' (quality, 20 steps). "
                "Default size 1024x1024. Returns file path and download URL."
            ),
            inputSchema={
                "type": "object",
                "required": ["prompt"],
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "Text prompt describing the image to generate",
                    },
                    "model": {
                        "type": "string",
                        "enum": ["schnell", "dev"],
                        "description": "schnell=fast 4 steps, dev=quality 20 steps",
                    },
                    "width": {
                        "type": "integer",
                        "description": "Image width in pixels, multiple of 64 (e.g. 512, 768, 1024)",
                    },
                    "height": {
                        "type": "integer",
                        "description": "Image height in pixels, multiple of 64 (e.g. 512, 768, 1024)",
                    },
                    "steps": {
                        "type": "integer",
                        "description": "Inference steps: 4 for schnell, 20 for dev",
                    },
                    "seed": {
                        "type": "integer",
                        "description": "Random seed for reproducibility",
                    },
                    "quantize": {
                        "type": "integer",
                        "enum": [4, 8],
                        "description": "Quantization bits: 4=faster, 8=better quality",
                    },
                    "guidance": {
                        "type": "number",
                        "description": "Guidance scale for dev model only, range 1.0-10.0, default 3.5",
                    },
                },
            },
        ),
        types.Tool(
            name="list_generated_images",
            description="List recently generated images in the output directory",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Max number of files to list, default 10",
                    }
                },
            },
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    if name == "generate_image":
        return await _mcp_generate(arguments)
    if name == "list_generated_images":
        return await _list_images(arguments)
    raise ValueError(f"Unknown tool: {name}")


async def _mcp_generate(args: dict) -> list[types.TextContent]:
    prompt   = args["prompt"]
    model    = args.get("model", "schnell")
    width    = args.get("width", 1024)
    height   = args.get("height", 1024)
    seed     = args.get("seed", None)
    quantize = args.get("quantize", None)
    guidance = args.get("guidance", 3.5)
    steps    = args.get("steps", 4 if model == "schnell" else 20)
    try:
        filename, output_path = await do_generate(
            prompt, model, width, height, steps, seed, quantize, guidance
        )
        download_url = f"http://{HOST_IP}:{PORT}/images/{filename}"
        return [types.TextContent(
            type="text",
            text=(
                f"✅ Image generated!\n"
                f"Path     : {output_path}\n"
                f"Download : {download_url}\n"
                f"Model    : {model} | {width}x{height} | {steps} steps"
                + (f" | seed={seed}" if seed is not None else "")
            ),
        )]
    except asyncio.TimeoutError:
        return [types.TextContent(type="text", text="⏱ Timeout: generation took >15 min")]
    except Exception as exc:
        return [types.TextContent(type="text", text=f"❌ Error: {exc}")]


async def _list_images(args: dict) -> list[types.TextContent]:
    limit = args.get("limit", 10)
    files = sorted(OUTPUT_DIR.glob("*.png"), key=lambda f: f.stat().st_mtime, reverse=True)[:limit]
    if not files:
        return [types.TextContent(type="text", text=f"No images found in {OUTPUT_DIR}")]
    lines = [f"Generated images in {OUTPUT_DIR}:\n"]
    for f in files:
        mb  = f.stat().st_size / 1024 / 1024
        url = f"http://{HOST_IP}:{PORT}/images/{f.name}"
        lines.append(f"  {f.name} ({mb:.1f} MB) → {url}")
    return [types.TextContent(type="text", text="\n".join(lines))]


# ──────────────────────────────────────────────
# Web UI HTML (inlined)
# ──────────────────────────────────────────────
WEB_UI_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>FLUX Image Studio</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=DM+Mono:ital,wght@0,300;0,400;0,500;1,300&family=Syne:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

  :root {
    --bg:      #0a0a0a;
    --surface: #111111;
    --border:  #222222;
    --accent:  #e8ff47;
    --accent2: #ff6b35;
    --text:    #f0f0f0;
    --muted:   #555555;
    --radius:  4px;
  }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: 'DM Mono', monospace;
    min-height: 100vh;
    display: grid;
    grid-template-columns: 380px 1fr;
    grid-template-rows: auto 1fr auto;
  }

  header {
    grid-column: 1 / -1;
    border-bottom: 1px solid var(--border);
    padding: 18px 28px;
    display: flex;
    align-items: baseline;
    gap: 14px;
  }
  header h1 {
    font-family: 'Syne', sans-serif;
    font-weight: 800;
    font-size: 1.3rem;
    letter-spacing: -0.02em;
    color: var(--accent);
  }
  header span { font-size: 0.65rem; color: var(--muted); letter-spacing: 0.12em; text-transform: uppercase; }

  /* ── Left panel ── */
  .panel {
    border-right: 1px solid var(--border);
    padding: 24px 20px;
    display: flex;
    flex-direction: column;
    gap: 18px;
    overflow-y: auto;
  }

  .field { display: flex; flex-direction: column; gap: 5px; }

  label {
    font-size: 0.62rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--muted);
  }

  textarea, input, select {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    color: var(--text);
    font-family: 'DM Mono', monospace;
    font-size: 0.8rem;
    padding: 9px 11px;
    transition: border-color 0.15s;
    outline: none;
    width: 100%;
  }
  textarea:focus, input:focus, select:focus { border-color: var(--accent); }
  textarea { resize: vertical; min-height: 110px; line-height: 1.55; }
  select {
    cursor: pointer;
    appearance: none;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='10' viewBox='0 0 10 10'%3E%3Cpath fill='%23555' d='M5 7L0 2h10z'/%3E%3C/svg%3E");
    background-repeat: no-repeat;
    background-position: right 10px center;
    padding-right: 28px;
  }

  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }

  .model-toggle {
    display: grid;
    grid-template-columns: 1fr 1fr;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    overflow: hidden;
  }
  .model-toggle input { display: none; }
  .model-toggle label {
    text-align: center;
    padding: 9px;
    cursor: pointer;
    font-size: 0.72rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--muted);
    transition: all 0.15s;
    border-radius: 0;
  }
  .model-toggle input:checked + label { background: var(--accent); color: #000; font-weight: 500; }

  #btn-generate {
    background: var(--accent);
    color: #000;
    border: none;
    border-radius: var(--radius);
    font-family: 'Syne', sans-serif;
    font-weight: 700;
    font-size: 0.82rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    padding: 13px;
    cursor: pointer;
    transition: all 0.15s;
  }
  #btn-generate:hover:not(:disabled) { background: #d4eb00; transform: translateY(-1px); }
  #btn-generate:disabled { opacity: 0.4; cursor: not-allowed; transform: none; }

  #status {
    font-size: 0.7rem;
    color: var(--muted);
    display: flex;
    align-items: center;
    gap: 8px;
    min-height: 18px;
  }
  .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--muted); flex-shrink: 0; }
  .dot.running { background: var(--accent); animation: pulse 1s ease-in-out infinite; }
  .dot.done    { background: #4caf50; }
  .dot.error   { background: var(--accent2); }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.3} }
  #timer { margin-left: auto; font-variant-numeric: tabular-nums; }

  .divider { border: none; border-top: 1px solid var(--border); }

  /* ── Right panel (output) ── */
  .output {
    padding: 28px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
  }

  .placeholder {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
    color: var(--muted);
  }
  .placeholder svg { opacity: 0.12; }
  .placeholder p { font-size: 0.72rem; letter-spacing: 0.1em; text-transform: uppercase; }

  #progress-wrap {
    display: none;
    flex-direction: column;
    align-items: center;
    gap: 14px;
    width: 100%;
    max-width: 380px;
  }
  .progress-bar { width: 100%; height: 2px; background: var(--border); border-radius: 1px; overflow: hidden; }
  .progress-fill {
    height: 100%;
    background: var(--accent);
    animation: indeterminate 1.8s ease-in-out infinite;
  }
  @keyframes indeterminate {
    0%   { transform: translateX(-100%); width: 55%; }
    50%  { transform: translateX(80%);   width: 55%; }
    100% { transform: translateX(220%);  width: 55%; }
  }
  #progress-label { font-size: 0.68rem; color: var(--muted); letter-spacing: 0.08em; }

  #result-card {
    display: none;
    flex-direction: column;
    align-items: center;
    gap: 16px;
    width: 100%;
    max-width: 680px;
    animation: fadeUp 0.35s ease both;
  }
  @keyframes fadeUp { from{opacity:0;transform:translateY(14px)} to{opacity:1;transform:none} }

  #result-img {
    width: 100%;
    border-radius: 6px;
    border: 1px solid var(--border);
    display: block;
  }

  .result-meta {
    width: 100%;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 12px 14px;
    font-size: 0.7rem;
    color: var(--muted);
    line-height: 1.9;
  }
  .result-meta strong { color: var(--text); }

  .result-actions { display: flex; gap: 10px; width: 100%; }

  .btn-dl {
    flex: 1;
    background: var(--accent);
    color: #000;
    border: none;
    border-radius: var(--radius);
    font-family: 'Syne', sans-serif;
    font-weight: 700;
    font-size: 0.78rem;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    padding: 11px;
    cursor: pointer;
    text-decoration: none;
    text-align: center;
    transition: background 0.15s;
  }
  .btn-dl:hover { background: #d4eb00; }

  .btn-copy {
    background: transparent;
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    font-family: 'DM Mono', monospace;
    font-size: 0.72rem;
    padding: 11px 14px;
    cursor: pointer;
    transition: all 0.15s;
    white-space: nowrap;
  }
  .btn-copy:hover { border-color: var(--accent); color: var(--accent); }

  /* ── History strip ── */
  #history {
    grid-column: 1 / -1;
    border-top: 1px solid var(--border);
    padding: 12px 28px;
    display: flex;
    gap: 10px;
    overflow-x: auto;
  }
  #history:empty { display: none; }
  .history-thumb {
    flex-shrink: 0;
    width: 64px; height: 64px;
    border-radius: 3px;
    border: 1px solid var(--border);
    object-fit: cover;
    cursor: pointer;
    transition: border-color 0.15s, transform 0.15s;
  }
  .history-thumb:hover { border-color: var(--accent); transform: scale(1.06); }
</style>
</head>
<body>

<header>
  <h1>FLUX Studio</h1>
  <span>local · apple silicon · mflux</span>
</header>

<aside class="panel">
  <div class="field">
    <label>Prompt</label>
    <textarea id="prompt" placeholder="Describe the image you want to generate…"></textarea>
  </div>

  <div class="field">
    <label>Model</label>
    <div class="model-toggle">
      <input type="radio" name="model" id="m-schnell" value="schnell" checked>
      <label for="m-schnell">Schnell · fast</label>
      <input type="radio" name="model" id="m-dev" value="dev">
      <label for="m-dev">Dev · quality</label>
    </div>
  </div>

  <div class="row">
    <div class="field">
      <label>Width</label>
      <select id="width">
        <option value="512">512</option>
        <option value="768">768</option>
        <option value="1024" selected>1024</option>
        <option value="1280">1280</option>
        <option value="1440">1440</option>
      </select>
    </div>
    <div class="field">
      <label>Height</label>
      <select id="height">
        <option value="512">512</option>
        <option value="768">768</option>
        <option value="1024" selected>1024</option>
        <option value="1280">1280</option>
        <option value="1440">1440</option>
      </select>
    </div>
  </div>

  <div class="row">
    <div class="field">
      <label>Steps</label>
      <input type="number" id="steps" placeholder="auto" min="1" max="50">
    </div>
    <div class="field">
      <label>Seed</label>
      <input type="number" id="seed" placeholder="random" min="0">
    </div>
  </div>

  <div class="row">
    <div class="field">
      <label>Quantize</label>
      <select id="quantize">
        <option value="">none</option>
        <option value="8">8-bit</option>
        <option value="4">4-bit · faster</option>
      </select>
    </div>
    <div class="field">
      <label>Guidance (dev)</label>
      <input type="number" id="guidance" value="3.5" min="1" max="10" step="0.5">
    </div>
  </div>

  <hr class="divider">

  <button id="btn-generate">Generate Image</button>

  <div id="status">
    <div class="dot" id="dot"></div>
    <span id="status-text">Ready</span>
    <span id="timer"></span>
  </div>
</aside>

<main class="output">
  <div class="placeholder" id="placeholder">
    <svg width="72" height="72" viewBox="0 0 72 72" fill="none">
      <rect x="6" y="6" width="60" height="60" rx="6" stroke="#f0f0f0" stroke-width="1.5"/>
      <circle cx="25" cy="27" r="7" stroke="#f0f0f0" stroke-width="1.5"/>
      <path d="M6 48l17-13 11 9 13-16 19 20" stroke="#f0f0f0" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
    <p>Your image will appear here</p>
  </div>

  <div id="progress-wrap">
    <div class="progress-bar"><div class="progress-fill"></div></div>
    <div id="progress-label">Initializing model…</div>
  </div>

  <div id="result-card">
    <img id="result-img" src="" alt="Generated image">
    <div class="result-meta" id="result-meta"></div>
    <div class="result-actions">
      <a id="btn-download" class="btn-dl" href="#" download>↓ Download PNG</a>
      <button class="btn-copy" id="btn-copy-url">Copy URL</button>
    </div>
  </div>
</main>

<div id="history"></div>

<script>
const $ = id => document.getElementById(id);

const progressMessages = [
  'Initializing model…',
  'Encoding text prompt…',
  'Running diffusion steps…',
  'Denoising latents…',
  'Decoding image…',
  'Almost there…',
];

let timerInterval = null;
let startTime     = null;

function startTimer() {
  startTime = Date.now();
  let msgIdx = 0;
  timerInterval = setInterval(() => {
    const s = ((Date.now() - startTime) / 1000).toFixed(1);
    $('timer').textContent = `${s}s`;
    const newIdx = Math.min(
      Math.floor((Date.now() - startTime) / 7000),
      progressMessages.length - 1
    );
    if (newIdx !== msgIdx) {
      msgIdx = newIdx;
      $('progress-label').textContent = progressMessages[msgIdx];
    }
  }, 100);
}

function stopTimer() { clearInterval(timerInterval); }

function setStatus(state, text) {
  $('dot').className = `dot ${state}`;
  $('status-text').textContent = text;
}

function show(id) {
  ['placeholder','progress-wrap','result-card'].forEach(n => {
    const el = $(n);
    el.style.display = (n === id)
      ? (n === 'result-card' ? 'flex' : n === 'progress-wrap' ? 'flex' : 'flex')
      : 'none';
  });
}

function addHistory(imgUrl) {
  const th = document.createElement('img');
  th.src = imgUrl;
  th.className = 'history-thumb';
  th.title = imgUrl.split('/').pop();
  th.onclick = () => {
    $('result-img').src = imgUrl;
    $('btn-download').href = imgUrl;
    $('btn-download').download = imgUrl.split('/').pop();
    show('result-card');
  };
  $('history').prepend(th);
}

$('btn-generate').addEventListener('click', async () => {
  const prompt = $('prompt').value.trim();
  if (!prompt) { $('prompt').focus(); return; }

  const model    = document.querySelector('input[name="model"]:checked').value;
  const width    = parseInt($('width').value);
  const height   = parseInt($('height').value);
  const stepsRaw = $('steps').value.trim();
  const seedRaw  = $('seed').value.trim();
  const qRaw     = $('quantize').value;
  const guidance = parseFloat($('guidance').value) || 3.5;

  const body = { prompt, model, width, height, guidance };
  if (stepsRaw) body.steps    = parseInt(stepsRaw);
  if (seedRaw)  body.seed     = parseInt(seedRaw);
  if (qRaw)     body.quantize = parseInt(qRaw);

  $('btn-generate').disabled = true;
  setStatus('running', 'Generating…');
  show('progress-wrap');
  $('progress-label').textContent = progressMessages[0];
  startTimer();

  try {
    const resp = await fetch('/api/generate', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(body),
    });
    const data = await resp.json();
    stopTimer();

    if (!resp.ok || data.error) {
      setStatus('error', 'Error');
      show('placeholder');
      alert(`❌ ${data.error || 'Unknown error'}`);
      return;
    }

    const elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
    setStatus('done', `Done in ${elapsed}s`);

    $('result-img').src       = data.url;
    $('btn-download').href     = data.url;
    $('btn-download').download = data.filename;
    $('result-meta').innerHTML = `
      <strong>Prompt</strong>  ${data.prompt}<br>
      <strong>Model</strong>   ${data.model} &nbsp;·&nbsp;
      <strong>Size</strong>    ${data.width}×${data.height} &nbsp;·&nbsp;
      <strong>Steps</strong>   ${data.steps}
      ${data.seed !== null ? ` &nbsp;·&nbsp; <strong>Seed</strong> ${data.seed}` : ''}
    `.trim();

    $('btn-copy-url').onclick = () => {
      navigator.clipboard.writeText(data.url).then(() => {
        $('btn-copy-url').textContent = 'Copied!';
        setTimeout(() => { $('btn-copy-url').textContent = 'Copy URL'; }, 1500);
      });
    };

    show('result-card');
    addHistory(data.url);

  } catch (err) {
    stopTimer();
    setStatus('error', 'Network error');
    show('placeholder');
    alert(`❌ Network error: ${err.message}`);
  } finally {
    $('btn-generate').disabled = false;
  }
});

// Auto-update steps placeholder when model changes
document.querySelectorAll('input[name="model"]').forEach(r => {
  r.addEventListener('change', () => {
    const s = $('steps');
    if (!s.value) s.placeholder = r.value === 'schnell' ? 'auto (4)' : 'auto (20)';
  });
});
</script>
</body>
</html>"""


# ──────────────────────────────────────────────
# Mode: stdio
# ──────────────────────────────────────────────
async def run_stdio() -> None:
    from mcp.server.stdio import stdio_server
    print("[flux-mcp] Starting in stdio mode", file=sys.stderr)
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


# ──────────────────────────────────────────────
# Mode: http  (SSE MCP + Web UI + REST API)
# ──────────────────────────────────────────────
def run_http() -> None:
    try:
        import uvicorn
        from starlette.applications import Starlette
        from starlette.routing import Route, Mount
        from starlette.requests import Request
        from starlette.responses import HTMLResponse, JSONResponse
        from starlette.staticfiles import StaticFiles
        from mcp.server.sse import SseServerTransport
    except ImportError as e:
        print(f"[flux-mcp] Missing dependency: {e}", file=sys.stderr)
        print("[flux-mcp] Run: pip install uvicorn starlette", file=sys.stderr)
        sys.exit(1)

    sse_transport = SseServerTransport("/messages/")

    async def handle_sse(request: Request):
        async with sse_transport.connect_sse(
            request.scope, request.receive, request._send
        ) as streams:
            await app.run(streams[0], streams[1], app.create_initialization_options())

    async def handle_ui(request: Request):
        return HTMLResponse(WEB_UI_HTML)

    async def handle_api_generate(request: Request):
        try:
            data     = await request.json()
            prompt   = data.get("prompt", "").strip()
            if not prompt:
                return JSONResponse({"error": "prompt is required"}, status_code=400)

            model    = data.get("model", "schnell")
            width    = int(data.get("width", 1024))
            height   = int(data.get("height", 1024))
            seed     = data.get("seed", None)
            quantize = data.get("quantize", None)
            guidance = float(data.get("guidance", 3.5))
            steps    = int(data.get("steps", 4 if model == "schnell" else 20))

            filename, output_path = await do_generate(
                prompt, model, width, height, steps, seed, quantize, guidance
            )
            url = f"http://{HOST_IP}:{PORT}/images/{filename}"
            return JSONResponse({
                "url":      url,
                "filename": filename,
                "path":     str(output_path),
                "prompt":   prompt,
                "model":    model,
                "width":    width,
                "height":   height,
                "steps":    steps,
                "seed":     seed,
            })
        except asyncio.TimeoutError:
            return JSONResponse({"error": "Generation timed out (>15 min)"}, status_code=504)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=500)

    starlette_app = Starlette(
        routes=[
            Route("/",             endpoint=handle_ui),
            Route("/api/generate", endpoint=handle_api_generate, methods=["POST"]),
            Route("/sse",          endpoint=handle_sse),
            Mount("/messages/",    app=sse_transport.handle_post_message),
            Mount("/images/",      app=StaticFiles(directory=str(OUTPUT_DIR)), name="images"),
        ]
    )

    print(f"[flux-mcp] Starting HTTP server  {HOST}:{PORT}", file=sys.stderr)
    print(f"[flux-mcp] Web UI    → http://{HOST_IP}:{PORT}/",        file=sys.stderr)
    print(f"[flux-mcp] MCP SSE   → http://{HOST_IP}:{PORT}/sse",     file=sys.stderr)
    print(f"[flux-mcp] Images    → http://{HOST_IP}:{PORT}/images/", file=sys.stderr)
    uvicorn.run(starlette_app, host=HOST, port=PORT)


# ──────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────
if __name__ == "__main__":
    if SERVER_MODE == "http":
        run_http()
    else:
        asyncio.run(run_stdio())
