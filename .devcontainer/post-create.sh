#!/usr/bin/env bash
# Runs once when the codespace / dev container is created.
# Safe to re-run by hand:  bash .devcontainer/post-create.sh
set -euo pipefail

# pixi (https://pixi.sh) manages the Python environment for scripts/.
# devcontainer.json puts ~/.pixi/bin on PATH (remoteEnv), so the installer
# doesn't need to edit shell rc files.
export PIXI_HOME="$HOME/.pixi"
export PATH="$PIXI_HOME/bin:$PATH"

# pixi doesn't detect glibc in this image, so devcontainer.json declares it
# with CONDA_OVERRIDE_GLIBC. Make sure the real glibc is at least that new.
export CONDA_OVERRIDE_GLIBC="${CONDA_OVERRIDE_GLIBC:-2.28}"
real_glibc="$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')"
echo "glibc: ${real_glibc:-unknown} (declared to pixi as ${CONDA_OVERRIDE_GLIBC})"
if [ -n "$real_glibc" ] && \
   [ "$(printf '%s\n%s\n' "$CONDA_OVERRIDE_GLIBC" "$real_glibc" | sort -V | head -1)" != "$CONDA_OVERRIDE_GLIBC" ]; then
  echo "ERROR: glibc $real_glibc is older than CONDA_OVERRIDE_GLIBC=$CONDA_OVERRIDE_GLIBC" >&2
  exit 1
fi

if ! command -v pixi >/dev/null 2>&1; then
  curl -fsSL https://pixi.sh/install.sh | PIXI_NO_PATH_UPDATE=1 bash
fi
pixi --version

pixi install --locked

echo
echo "Ready. Start the admin server with:  pixi run admin   (port 5001)"
