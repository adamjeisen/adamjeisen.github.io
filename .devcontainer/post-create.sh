#!/usr/bin/env bash
# Runs once when the codespace / dev container is created.
set -euo pipefail

# pixi (https://pixi.sh) manages the Python environment for scripts/.
if ! command -v pixi >/dev/null 2>&1 && [ ! -x "$HOME/.pixi/bin/pixi" ]; then
  curl -fsSL https://pixi.sh/install.sh | bash
fi
export PATH="$HOME/.pixi/bin:$PATH"

pixi install --locked

echo
echo "Ready. Start the admin server with:  pixi run admin   (port 5001)"
