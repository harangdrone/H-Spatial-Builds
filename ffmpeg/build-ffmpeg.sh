#!/bin/bash
# Build the FFmpeg libraries from the official source.  Usage: ffmpeg/build-ffmpeg.sh <work folder> <install folder>
# Runs on macOS (clang) and on Windows inside MSYS2 MINGW64 (gcc).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; W="$(mkdir -p "$1" && cd "$1" && pwd)"; P="$(mkdir -p "$2" && cd "$2" && pwd)"
. "$HERE/versions.env"
# the commit of these scripts: from git, or from GitHub Actions where the build shell has no git
if command -v git > /dev/null && git -C "$HERE" rev-parse HEAD > /dev/null 2>&1; then
  [ -z "$(git -C "$HERE" status --porcelain --untracked-files=no)" ] || { echo "the build scripts have changes that are not committed"; exit 1; }
  REV="$(git -C "$HERE" rev-parse HEAD)"
else
  REV="${GITHUB_SHA:-}"
fi
[ -n "$REV" ] || { echo "cannot tell the commit of the build scripts"; exit 1; }
cd "$W"
T="ffmpeg-$FFMPEG_VERSION.tar.xz"
[ -f "$T" ] || curl -sfLO "https://ffmpeg.org/releases/$T"
echo "$FFMPEG_SHA256  $T" | shasum -a 256 -c - 2>/dev/null || echo "$FFMPEG_SHA256  $T" | sha256sum -c -
rm -rf "ffmpeg-$FFMPEG_VERSION" && tar xf "$T" && cd "ffmpeg-$FFMPEG_VERSION"
case "$(uname -s)" in
  Darwin) export MACOSX_DEPLOYMENT_TARGET=12.0
          EXTRA=(--enable-videotoolbox --disable-arm-crc --disable-pmull --extra-cflags=-mmacosx-version-min=12.0 --extra-ldflags=-mmacosx-version-min=12.0) ;;
  *)      EXTRA=(--arch=x86_64 --target-os=mingw64 --enable-w32threads --disable-pthreads --enable-d3d11va --enable-dxva2 --disable-filter=gfxcapture --extra-ldflags=-static-libgcc) ;;
esac
./configure --prefix="$P" $(tr -d '\r' < "$HERE/options.txt" | tr '\n' ' ') "${EXTRA[@]}"
grep -E "^License" ffbuild/config.log || true
# stop when anything of H.265 (HEVC), H.266 (VVC), EVC or LCEVC is switched on
if grep -E "^#define CONFIG_[A-Z0-9_]*(HEVC|H265|VVC|H266|EVC|LCEVC)[A-Z0-9_]* 1" config.h config_components.h; then
  echo "a codec that must not be built is enabled"; exit 1
fi
make -j"$(getconf _NPROCESSORS_ONLN)"
make install
if [ "$(uname -s)" != Darwin ]; then
  # the libraries of the compiler package that the DLLs load (zlib ...) go next to them, with their license texts
  for d in $(objdump -p "$P"/bin/*.dll | awk '/DLL Name/{print $3}' | sort -u); do
    if [ -f "/mingw64/bin/$d" ]; then
      pkg="$(pacman -Qqo "/mingw64/bin/$d")"; short="${pkg#mingw-w64-x86_64-}"
      cp "/mingw64/bin/$d" "$P/bin/"; echo "bundled $d ($pkg)"
      mkdir -p "$P/licenses/$short" && cp -r "/mingw64/share/licenses/$short/." "$P/licenses/$short/"
    fi
  done
  # the DLLs contain code of the MinGW-w64 runtime and of the GCC runtime library: their notices go with them
  mkdir -p "$P/licenses/mingw-w64" "$P/licenses/gcc-runtime"
  n="$(find /mingw64/share/licenses -name 'COPYING.MinGW-w64-runtime.txt' | head -1)"
  [ -n "$n" ] || { echo "COPYING.MinGW-w64-runtime.txt was not found"; ls /mingw64/share/licenses; exit 1; }
  cp "$n" "$P/licenses/mingw-w64/"
  for f in /mingw64/share/licenses/gcc-libs/COPYING.RUNTIME /mingw64/share/licenses/gcc-libs/COPYING3 /mingw64/share/licenses/gcc/COPYING.RUNTIME; do
    [ -f "$f" ] && cp "$f" "$P/licenses/gcc-runtime/" || true
  done
fi
# the source this build was made from, to be published next to the libraries
cp "$W/$T" "$P/ffmpeg-$FFMPEG_VERSION-source.tar.xz"
# what a receiver of the libraries needs: the license texts, where the source is, and how it was built
mkdir -p "$P/licenses"
cp LICENSE.md COPYING.LGPLv2.1 COPYING.LGPLv3 "$P/licenses/"
{ echo "FFmpeg $FFMPEG_VERSION, built from the unchanged official source"
  echo "Source: https://ffmpeg.org/releases/$T (sha256 $FFMPEG_SHA256)"
  echo "Built from https://github.com/harangdrone/H-Spatial-Builds at commit $REV (ffmpeg/build-ffmpeg.sh)"
  echo "Build environment: $(uname -srm); $(cc --version 2>/dev/null | head -1 || gcc --version | head -1)$([ "$(uname -s)" = Darwin ] && echo "; Xcode $(xcodebuild -version 2>/dev/null | tr '\n' ' '); SDK $(xcrun --show-sdk-version 2>/dev/null)")"
  echo "Configure options: $(tr -d '\r' < "$HERE/options.txt" | tr '\n' ' ')${EXTRA[*]}"
  echo "The libraries are linked dynamically and can be replaced by a build of the same version."
} > "$P/licenses/FFMPEG-BUILD.txt"
# the notices written in the compiled source files (needs Python; on Windows the workflow runs it after this script)
PY="$(command -v python3 || command -v python || true)"
if [ -n "$PY" ]; then "$PY" "$HERE/../tools/notices.py" ffmpeg "$PWD" "$P/licenses/FILE-NOTICES.txt"; fi
