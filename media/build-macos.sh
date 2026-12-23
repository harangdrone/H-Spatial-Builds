#!/bin/bash
# Build hs-media for macOS.  Usage: media/build-macos.sh <output folder>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
mkdir -p "$OUT/hs-media"
clang -fobjc-arc -O2 -Wall -mmacosx-version-min=12.0 -framework Foundation -framework AVFoundation -framework CoreMedia \
  -framework CoreVideo -framework ImageIO -framework CoreGraphics -framework Accelerate "$HERE/hs-media.m" -o "$OUT/hs-media/hs-media"
codesign --force --sign - "$OUT/hs-media/hs-media"
cp "$HERE/../LICENSE" "$OUT/hs-media/LICENSE.txt"
