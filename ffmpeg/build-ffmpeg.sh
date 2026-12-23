#!/bin/bash
# Build the FFmpeg libraries from the official source.  Usage: ffmpeg/build-ffmpeg.sh <work folder> <install folder>
# Runs on macOS (clang) and on Windows inside MSYS2 MINGW64 (gcc).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; W="$(mkdir -p "$1" && cd "$1" && pwd)"; P="$(mkdir -p "$2" && cd "$2" && pwd)"
. "$HERE/versions.env"
cd "$W"
T="ffmpeg-$FFMPEG_VERSION.tar.xz"
[ -f "$T" ] || curl -sfLO "https://ffmpeg.org/releases/$T"
echo "$FFMPEG_SHA256  $T" | shasum -a 256 -c - 2>/dev/null || echo "$FFMPEG_SHA256  $T" | sha256sum -c -
rm -rf "ffmpeg-$FFMPEG_VERSION" && tar xf "$T" && cd "ffmpeg-$FFMPEG_VERSION"
case "$(uname -s)" in
  Darwin) export MACOSX_DEPLOYMENT_TARGET=12.0
          EXTRA=(--enable-videotoolbox --extra-cflags=-mmacosx-version-min=12.0 --extra-ldflags=-mmacosx-version-min=12.0) ;;
  *)      EXTRA=(--arch=x86_64 --target-os=mingw64 --enable-w32threads --disable-pthreads --enable-d3d11va --enable-dxva2 --disable-filter=gfxcapture --extra-ldflags=-static-libgcc) ;;
esac
./configure --prefix="$P" $(tr -d '\r' < "$HERE/options.txt" | tr '\n' ' ') "${EXTRA[@]}"
grep -E "^License" ffbuild/config.log || true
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
fi
# what a receiver of the libraries needs: the license texts, where the source is, and how it was built
mkdir -p "$P/licenses"
cp LICENSE.md COPYING.LGPLv2.1 COPYING.LGPLv3 "$P/licenses/"
{ echo "FFmpeg $FFMPEG_VERSION, built from the unchanged official source"
  echo "Source: https://ffmpeg.org/releases/$T (sha256 $FFMPEG_SHA256)"
  echo "Build script: https://github.com/harangdrone/H-Spatial-Builds (ffmpeg/build-ffmpeg.sh)"
  echo "Configure options: $(tr -d '\r' < "$HERE/options.txt" | tr '\n' ' ')${EXTRA[*]}"
  echo "The libraries are linked dynamically and can be replaced by a build of the same version."
} > "$P/licenses/FFMPEG-BUILD.txt"
