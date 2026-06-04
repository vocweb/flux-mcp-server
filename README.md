# Flux MCP Server

A lightweight [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server that exposes **FLUX.1** image generation on **Apple Silicon** through [MFLUX](https://github.com/filipstrand/mflux). It works as a local `stdio` MCP server for editors/agents (Claude Code, Codex CLI, Antigravity, Cursor, Windsurf, etc.) and as an HTTP server with a built-in Web UI for remote use.

> 100% local. No API keys. Uses Apple's MLX framework via MFLUX. MIT licensed.

---

## Features

- **`generate_image`** tool — generate an image from a text prompt.
  - Models: `schnell` (fast, ~4 steps) or `dev` (quality, ~20 steps).
  - Configurable size, steps, seed, quantization (4/8-bit), guidance.
- **`list_generated_images`** tool — list recent outputs.
- **Two run modes**:
  - `stdio` — direct integration with any MCP-compatible client.
  - `http` — SSE MCP endpoint + REST API + Web UI at `/`.
- **Web UI** — clean dark interface for prompting and browsing history.

Generated images are saved to `~/Pictures/mflux-output/`.

---

## Requirements

- macOS on **Apple Silicon** (M1/M2/M3/M4).
- **Python 3.10+**.
- [MFLUX](https://github.com/filipstrand/mflux) installed and `mflux-generate` available in `PATH` (or set via `MFLUX_BIN`).

---

## Installation

```bash
git clone git@github.com:vocweb/flux-mcp-server.git
cd flux-mcp-server

python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade pip
pip install mcp mflux

# Only needed for HTTP mode:
pip install uvicorn starlette
```

Verify MFLUX is on your PATH:

```bash
which mflux-generate
```

If it lives elsewhere, export `MFLUX_BIN=/absolute/path/to/mflux-generate`.

---

## Running

### stdio mode (default — for local MCP clients)

```bash
python src/flux_mcp_server.py
```

### HTTP mode (Web UI + remote MCP via SSE)

```bash
SERVER_MODE=http HOST=0.0.0.0 PORT=8765 HOST_IP=127.0.0.1 \
  python src/flux_mcp_server.py
```

Then open:

- Web UI:   `http://127.0.0.1:8765/`
- MCP SSE:  `http://127.0.0.1:8765/sse`
- Images:   `http://127.0.0.1:8765/images/<filename>`

### Run as a background service with PM2

A sample `ecosystem.config.js` is included in `src/`. Adjust the paths to your install, then:

```bash
pm2 start src/ecosystem.config.js
pm2 logs flux-mcp
```

---

## Environment variables

| Variable      | Default          | Description                                     |
|---------------|------------------|-------------------------------------------------|
| `MFLUX_BIN`   | `mflux-generate` | Path to the `mflux-generate` executable.        |
| `SERVER_MODE` | `stdio`          | `stdio` or `http`.                              |
| `HOST`        | `0.0.0.0`        | Bind address (HTTP mode).                       |
| `PORT`        | `8765`           | Port (HTTP mode).                               |
| `HOST_IP`     | `127.0.0.1`      | IP shown in returned download URLs.             |

---

## Connecting from MCP clients

Replace `/abs/path/to/flux-mcp-server` with your checkout path. The `command` is usually the Python inside your virtualenv.

### Claude Code

Add to your MCP config (e.g. `~/.claude/mcp.json` or `.mcp.json` in your project):

```json
{
  "mcpServers": {
    "flux-image-gen": {
      "command": "/abs/path/to/flux-mcp-server/.venv/bin/python",
      "args": ["/abs/path/to/flux-mcp-server/src/flux_mcp_server.py"],
      "env": {
        "MFLUX_BIN": "/Users/you/.local/bin/mflux-generate"
      }
    }
  }
}
```

Or via CLI:

```bash
claude mcp add flux-image-gen \
  /abs/path/to/flux-mcp-server/.venv/bin/python \
  /abs/path/to/flux-mcp-server/src/flux_mcp_server.py
```

### Codex CLI

In `~/.codex/config.toml`:

```toml
[mcp_servers.flux-image-gen]
command = "/abs/path/to/flux-mcp-server/.venv/bin/python"
args    = ["/abs/path/to/flux-mcp-server/src/flux_mcp_server.py"]

[mcp_servers.flux-image-gen.env]
MFLUX_BIN = "/Users/you/.local/bin/mflux-generate"
```

### Antigravity / Cursor / Windsurf / Cline

These editors all consume the same MCP JSON shape. Add an entry under `mcpServers`:

```json
{
  "mcpServers": {
    "flux-image-gen": {
      "command": "/abs/path/to/flux-mcp-server/.venv/bin/python",
      "args": ["/abs/path/to/flux-mcp-server/src/flux_mcp_server.py"]
    }
  }
}
```

- **Antigravity**: Settings → MCP Servers → Add.
- **Cursor**: Settings → MCP → Add new server.
- **Windsurf**: `~/.codeium/windsurf/mcp_config.json`.
- **Cline (VS Code)**: extension Settings → MCP Servers.

### Remote clients (HTTP / SSE)

Run the server in HTTP mode, then point your client at the SSE endpoint:

```
http://<host>:8765/sse
```

---

## Tool reference

### `generate_image`

| Field      | Type     | Notes                                                        |
|------------|----------|--------------------------------------------------------------|
| `prompt`   | string   | **Required.** Text description.                              |
| `model`    | enum     | `schnell` (default) or `dev`.                                |
| `width`    | integer  | Multiple of 64. Default `1024`.                              |
| `height`   | integer  | Multiple of 64. Default `1024`.                              |
| `steps`    | integer  | Default `4` (schnell) / `20` (dev).                          |
| `seed`     | integer  | Optional, for reproducibility.                               |
| `quantize` | 4 or 8   | Optional. 4-bit is fastest, 8-bit is higher quality.         |
| `guidance` | number   | `dev` only. Range ~1.0–10.0. Default `3.5`.                  |

Returns a text block with the local file path, an HTTP download URL, and run metadata.

### `list_generated_images`

| Field   | Type    | Notes                          |
|---------|---------|--------------------------------|
| `limit` | integer | Max files to list. Default 10. |

---

## REST API (HTTP mode)

`POST /api/generate` — JSON body mirroring the `generate_image` arguments. Returns:

```json
{
  "url": "http://127.0.0.1:8765/images/schnell_xxxxxxxx.png",
  "filename": "schnell_xxxxxxxx.png",
  "path": "/Users/you/Pictures/mflux-output/schnell_xxxxxxxx.png",
  "prompt": "...",
  "model": "schnell",
  "width": 1024,
  "height": 1024,
  "steps": 4,
  "seed": null
}
```

---

## Troubleshooting

- **`mflux-generate: command not found`** — install MFLUX, or set `MFLUX_BIN` to its absolute path.
- **First run is slow** — model weights are downloaded and cached on first use.
- **Out of memory** — try `quantize=4`, lower resolution, or fewer steps.
- **HTTP mode fails to start** — install `uvicorn` and `starlette` in your venv.

---

## License

MIT. See [`LICENSE`](./LICENSE).
