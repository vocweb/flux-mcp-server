const path = require("path");
const projectRoot = path.resolve(__dirname, "..");

module.exports = {
  apps: [{
    name: "flux-mcp",
    cwd: projectRoot,
    script: ".venv/bin/python3",
    args: "src/flux_mcp_server.py",
    interpreter: "none",
    env: {
      SERVER_MODE: "http",
      HOST:        "0.0.0.0",
      PORT:        "8765",
      HOST_IP:     "127.0.0.1",
      MFLUX_BIN:   "~/.local/bin/mflux-generate"
    },
    autorestart: true,
    watch: false,
    error_file: "~/logs/flux-mcp-error.log",
    out_file:   "~/logs/flux-mcp-out.log"
  }]
}
