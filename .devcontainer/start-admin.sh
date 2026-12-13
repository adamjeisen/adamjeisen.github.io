#!/usr/bin/env bash
# Starts the admin server (port 5001). devcontainer.json runs this every time
# you open the codespace, so there is no terminal step. It is safe to run by
# hand too:  bash .devcontainer/start-admin.sh
set -euo pipefail
cd "$(dirname "$0")/.."

export PATH="$HOME/.pixi/bin:$PATH"
export CONDA_OVERRIDE_GLIBC="${CONDA_OVERRIDE_GLIBC:-2.28}"

if ! command -v pixi >/dev/null 2>&1; then
  echo "pixi is not installed yet; running the setup script first." >&2
  bash .devcontainer/post-create.sh
fi

# Opening the codespace again (another tab, a reconnect) runs this again; the
# server from the first run is still there, so don't start a second one.
if curl -fsS -o /dev/null http://127.0.0.1:5001/api/publish/status 2>/dev/null; then
  echo "Admin server is already running on port 5001."
  exit 0
fi

exec pixi run admin
