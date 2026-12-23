#!/bin/bash
# Build hs-media for macOS.  Usage: media/build-macos.sh <output folder>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
[ -z "$(git -C "$HERE" status --porcelain --untracked-files=no)" ] || { echo "the build scripts have changes that are not committed"; exit 1; }
mkdir -p "$OUT/hs-media"
clang -fobjc-arc -O2 -Wall -mmacosx-version-min=12.0 -framework Foundation -framework AVFoundation -framework CoreMedia \
  -framework CoreVideo -framework ImageIO -framework CoreGraphics -framework Accelerate "$HERE/hs-media.m" -o "$OUT/hs-media/hs-media"
codesign --force --sign - "$OUT/hs-media/hs-media"
cp "$HERE/../LICENSE" "$OUT/hs-media/LICENSE.txt"
{ echo "hs-media, built from https://github.com/harangdrone/H-Spatial-Builds at commit $(git -C "$HERE" rev-parse HEAD) (media/build-macos.sh)"
  echo "Build environment: $(uname -srm); $(clang --version | head -1); Xcode $(xcodebuild -version 2>/dev/null | tr '\n' ' '); SDK $(xcrun --show-sdk-version 2>/dev/null)"
} > "$OUT/hs-media/BUILD-INFO.txt"
