# MFLUX CLI — Installation Guide (macOS Apple Silicon)

This document walks through installing the **MFLUX CLI** — a port of Black Forest Labs' **FLUX.1** image generation models to Apple Silicon, built on top of Apple's **MLX** framework — and getting the `mflux-generate` runner working end-to-end on a Mac.

Upstream project: <https://github.com/filipstrand/mflux>

---

## 1. Requirements

### 1.1 Hardware

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| Chip      | Apple Silicon (M1, M2, M3, or M4 — any variant) | M2 Pro / M3 Pro / M4 Pro or higher |
| Unified memory (RAM) | 16 GB (works only with 4-bit quantized models) | 32 GB+ for the full `dev` model in fp16 |
| Free disk space | ~15 GB (single quantized model) | 60–120 GB if you keep both `schnell` and `dev` plus LoRAs/ControlNet weights |
| Network | Required on first run to download model weights from Hugging Face (~24 GB per full model) | Wired or fast Wi-Fi |

> ⚠️ **Intel Macs are not supported.** MFLUX depends on MLX, which targets Apple Silicon GPUs only. Verify with `uname -m` — it must return `arm64`.

### 1.2 Operating system

- **macOS 13.5 (Ventura)** or newer. macOS 14 (Sonoma) / 15 (Sequoia) / 26 (Tahoe) are recommended for the latest MLX Metal kernels.
- The latest **Xcode Command Line Tools** must be installed (provides `clang`, `git`, and required headers).

### 1.3 Software & libraries

- **Python 3.10, 3.11, or 3.12** (3.13 is not yet officially supported by all MLX wheels).
- **pip ≥ 23.0** and **virtualenv** (or any environment manager such as `uv`, `pyenv`, or `conda`).
- **git** (for cloning the upstream repo if you want to install from source).
- A **Hugging Face account** plus an access token, because the `FLUX.1-dev` weights are gated. The `FLUX.1-schnell` weights are open and do not require a token.
- Core Python dependencies installed automatically by `pip install mflux`:
  - `mlx` (Apple's array framework)
  - `huggingface_hub`
  - `transformers`
  - `sentencepiece`
  - `Pillow`
  - `tqdm`, `numpy`, `safetensors`, `protobuf`

---

## 2. Installation

The steps below assume a clean Mac. Run them in **Terminal** (or iTerm2).

### Step 1 — Install the Xcode Command Line Tools

```bash
xcode-select --install
```

A GUI prompt appears the first time; accept it and wait until the install finishes. If the tools are already present you will see *"command line tools are already installed"* — that's fine.

### Step 2 — Install Homebrew (skip if you already have it)

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

After installation, follow the on-screen hint to add Homebrew to your `PATH`, for example:

```bash
echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> ~/.zprofile
eval "$(/opt/homebrew/bin/brew shellenv)"
```

### Step 3 — Install Python 3.12 and `git`

```bash
brew install python@3.12 git
```

Verify the architecture and Python version:

```bash
uname -m            # must print: arm64
python3.12 --version
```

### Step 4 — Create an isolated virtual environment

Keeping MFLUX inside its own venv avoids conflicts with the system Python.

```bash
mkdir -p ~/Apps/mflux && cd ~/Apps/mflux
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip setuptools wheel
```

You should now see `(.venv)` at the start of your shell prompt.

### Step 5 — Install the MFLUX runner

Pick **one** of the two options below.

#### Option A — Install the published package from PyPI (recommended)

```bash
pip install mflux
```

This pulls in `mlx`, `huggingface_hub`, `transformers`, and friends, and installs the following CLI entry points:

- `mflux-generate` — text-to-image
- `mflux-generate-controlnet` — ControlNet-guided generation
- `mflux-generate-in-context` — in-context / image-to-image
- `mflux-save` — convert and save quantized variants of a model

#### Option B — Install from source (latest unreleased commits)

```bash
git clone https://github.com/filipstrand/mflux.git
cd mflux
pip install -e .
```

Use this if you want to track `main` or contribute patches.

### Step 6 — Verify the runner is on your `PATH`

```bash
which mflux-generate
mflux-generate --help
```

The first command should print a path inside your venv such as `~/Apps/mflux/.venv/bin/mflux-generate`. The second prints the full list of CLI flags.

If the binary is not found, make sure the venv is activated (`source ~/Apps/mflux/.venv/bin/activate`) or export an absolute path:

```bash
export MFLUX_BIN="$HOME/Apps/mflux/.venv/bin/mflux-generate"
```

### Step 7 — Authenticate with Hugging Face (only for the `dev` model)

The `FLUX.1-dev` weights are gated. You must:

1. Create an account at <https://huggingface.co>.
2. Visit <https://huggingface.co/black-forest-labs/FLUX.1-dev> and click **"Agree and access repository"**.
3. Generate a **Read** token at <https://huggingface.co/settings/tokens>.
4. Log in from the terminal:

```bash
pip install -U "huggingface_hub[cli]"
huggingface-cli login
```

Paste the token when prompted. The `FLUX.1-schnell` model is open and does **not** require this step.

### Step 8 — First run (downloads weights automatically)

The very first invocation downloads ~24 GB of weights into `~/.cache/huggingface/hub/`. Make sure you are on a stable connection.

```bash
mflux-generate \
  --model schnell \
  --prompt "A serene Japanese garden at sunrise, ultra detailed, 35mm photo" \
  --steps 4 \
  --seed 42 \
  --width 1024 --height 1024 \
  --output ~/Pictures/mflux-first-run.png
```

When it finishes you will find the generated PNG at `~/Pictures/mflux-first-run.png`. Subsequent runs reuse the cached weights and start in a few seconds.

### Step 9 — (Optional) Save a quantized variant for lower memory use

If you have 16–24 GB of RAM, save a **4-bit** or **8-bit** quantized copy of the model once, then load it instantly afterwards:

```bash
mflux-save \
  --model schnell \
  --quantize 4 \
  --path ~/Models/mflux/schnell-q4
```

Re-use it with:

```bash
mflux-generate \
  --path ~/Models/mflux/schnell-q4 \
  --model schnell \
  --prompt "futuristic Hanoi skyline at dusk" \
  --steps 4 --seed 1 \
  --output ~/Pictures/hanoi.png
```

### Step 10 — (Optional) Make `mflux-generate` available system-wide

If you want to call the CLI without activating the venv every time, symlink it into `/usr/local/bin` (or any directory on your `PATH`):

```bash
sudo ln -sf "$HOME/Apps/mflux/.venv/bin/mflux-generate" /usr/local/bin/mflux-generate
```

Now `mflux-generate` works from any shell. The Flux MCP Server in this repository will auto-detect it via `MFLUX_BIN`.

---

## 3. Troubleshooting

| Symptom | Cause / Fix |
|---------|-------------|
| `zsh: command not found: mflux-generate` | The venv is not activated, or the symlink in Step 10 was skipped. |
| `RuntimeError: Metal is not available` | You are on an Intel Mac, or running Python under Rosetta. Reinstall an arm64 Python (`file $(which python3)` must report `Mach-O 64-bit executable arm64`). |
| `OSError: You are trying to access a gated repo` | You did not accept the FLUX.1-dev license, or `huggingface-cli login` was never run. Repeat Step 7. |
| Out-of-memory crash mid-generation | Use `--quantize 4` (or load a pre-saved q4 model from Step 9), reduce `--height` / `--width`, or close other GPU-heavy apps. |
| First run downloads 24 GB to the wrong disk | Set `HF_HOME` to a path with enough space, e.g. `export HF_HOME=/Volumes/ExternalSSD/hf-cache` before running. |

---

## 4. Uninstall

```bash
# Remove the venv and any saved models
rm -rf ~/Apps/mflux ~/Models/mflux

# Remove the cached Hugging Face weights (large!)
rm -rf ~/.cache/huggingface/hub/models--black-forest-labs--FLUX.1-*

# Remove the global symlink if you created one
sudo rm -f /usr/local/bin/mflux-generate
```

---

You now have a fully working **MFLUX CLI** on Apple Silicon and can plug it into the Flux MCP Server (see [`README.md`](./README.md)) for use from Claude Code, Cursor, Codex, or any other MCP-compatible client.
