#!/usr/bin/env bash
# Runs once when the codespace / dev container is created.
# Safe to re-run by hand:  bash .devcontainer/post-create.sh
set -euo pipefail

# pixi (https://pixi.sh) manages the Python environment for scripts/.
# devcontainer.json puts ~/.pixi/bin on PATH (remoteEnv), so the installer
# doesn't need to edit shell rc files.
export PIXI_HOME="$HOME/.pixi"
export PATH="$PIXI_HOME/bin:$PATH"
if ! command -v pixi >/dev/null 2>&1; then
  curl -fsSL https://pixi.sh/install.sh | PIXI_NO_PATH_UPDATE=1 bash
fi
pixi --version

pixi install --locked

echo
echo "Ready. Start the admin server with:  pixi run admin   (port 5001)"
