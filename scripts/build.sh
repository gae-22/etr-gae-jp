#!/usr/bin/env bash
set -euo pipefail

# Prefer user-local bin dirs so uv installed by the installer is picked up
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

echo "Installing uv via installer..."
curl -LsSf https://astral.sh/uv/install.sh | sh

echo "uv location: $(command -v uv)"
uv --version

echo "Syncing dependencies..."
if [ -f uv.lock ]; then
  uv sync --frozen --no-dev
else
  uv lock
  uv sync --no-dev
fi

echo "Build steps completed."
