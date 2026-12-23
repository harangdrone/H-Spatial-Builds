#!/bin/bash
# Build the PyAV wheel for macOS against the FFmpeg libraries of build-ffmpeg.sh, test it, check it and pack its source.
# Usage: ffmpeg/build-pyav-macos.sh <work folder> <ffmpeg install folder> <output folder>      (needs python3.12 on PATH)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; W="$(mkdir -p "$1" && cd "$1" && pwd)"; FF="$(cd "$2" && pwd)"; OUT="$(mkdir -p "$3" && cd "$3" && pwd)"
. "$HERE/versions.env"
cd "$W" && rm -rf venv raw fixed wheel unpacked sdist
python3.12 -m venv venv
venv/bin/pip -q install --upgrade pip delocate pkgconf wheel
# only our FFmpeg is visible to the build: no other pkg-config folders
export PKG_CONFIG="$(venv/bin/python -c 'import pkgconf, os; print(os.path.join(os.path.dirname(pkgconf.__file__), ".bin", "pkgconf"))')" PKG_CONFIG_LIBDIR="$FF/lib/pkgconfig" MACOSX_DEPLOYMENT_TARGET=12.0
unset PKG_CONFIG_PATH
venv/bin/pip wheel "av==$PYAV_VERSION" --no-binary av --no-deps --no-cache-dir -w raw
DYLD_LIBRARY_PATH="$FF/lib" venv/bin/delocate-wheel -w fixed raw/av-*.whl
venv/bin/python "$HERE/add_licenses.py" fixed/av-*.whl "$FF/licenses" wheel
venv/bin/python -m wheel tags --platform-tag macosx_12_0_arm64 --remove wheel/av-*.whl
venv/bin/pip -q install wheel/av-*.whl
venv/bin/python "$HERE/test_av.py"
venv/bin/python -m zipfile -e wheel/av-*.whl unpacked
venv/bin/python "$HERE/../tools/check_bundle.py" --no-local-paths unpacked
venv/bin/pip download "av==$PYAV_VERSION" --no-binary av --no-deps --no-cache-dir -d sdist
cp wheel/av-*.whl "$OUT/" && cp "$FF/licenses/FFMPEG-BUILD.txt" "$OUT/FFMPEG-BUILD-macos.txt"
venv/bin/python "$HERE/../tools/collect_sources.py" "$OUT/hs-pyav-macos-source.tar" --file "$FF"/ffmpeg-*-source.tar.xz --file sdist/av-* \
  --file "$FF/licenses/FFMPEG-BUILD.txt" --note "$HERE/SOURCE-NOTE.txt"
rm -f "$OUT"/*.README.txt
