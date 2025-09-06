#!/opt/homebrew/bin/bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")"/.. && pwd)"
HOOKS_DIR="$REPO_ROOT/hooks"

# Ensure executable bit
chmod +x "$HOOKS_DIR/pre-commit" 2>/dev/null || true

# Configure git to use repo hooks directory
git -C "$REPO_ROOT" config core.hooksPath hooks

echo "Configured git core.hooksPath=hooks"
echo "pre-commit will now run automatically from $HOOKS_DIR/pre-commit"
