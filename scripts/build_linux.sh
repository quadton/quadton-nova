#!/usr/bin/env bash
# Build a portable Linux bundle with PyInstaller. Run this on the target distribution;
# a bundle built on one distro is not guaranteed to run on another.
set -euo pipefail
cd "$(dirname "$0")/.."

python -m pip install --upgrade pip
python -m pip install -e ".[desktop,packaging]"

rm -rf build dist release
pyinstaller --noconfirm --clean --windowed \
  --name "quadton-nova" \
  --add-data "config:config" \
  --collect-submodules uvicorn \
  --collect-submodules sqlalchemy.dialects.sqlite \
  packaging/desktop_entry.py

mkdir -p release
tar -czf release/quadton-nova-linux.tar.gz -C dist quadton-nova

cat <<'EOF'
Built dist/quadton-nova and release/quadton-nova-linux.tar.gz.

This artifact has NOT been smoke-tested by the build script. Run it on the target
distribution and confirm that the window opens and the API responds before release.
An AppImage recipe lives in deployments/packaging.md.
EOF
