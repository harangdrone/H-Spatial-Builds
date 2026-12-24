#!/bin/bash
# Build COLMAP for macOS (Apple silicon) from source.  Usage: colmap/build-macos.sh <work folder> <output folder>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; W="$(mkdir -p "$1" && cd "$1" && pwd)"; OUT="$(mkdir -p "$2" && cd "$2" && pwd)"
. "$HERE/versions.env"
TRIPLET=arm64-osx-hs

# build tools in their own folder; only these and the system tools are on PATH
[ -x "$W/tools/bin/cmake" ] || { python3 -m venv "$W/tools" && "$W/tools/bin/pip" -q install cmake ninja pkgconf; }
[ -e "$W/tools/bin/pkg-config" ] || ln -s pkgconf "$W/tools/bin/pkg-config"
export PATH="$W/tools/bin:/usr/bin:/bin:/usr/sbin:/sbin" MACOSX_DEPLOYMENT_TARGET=12.0
IGNORE="/opt/homebrew;/usr/local;/opt/local"

# OpenMP runtime (LLVM)
if [ ! -f "$W/omp/install/lib/libomp.dylib" ]; then
  mkdir -p "$W/omp" && cd "$W/omp"
  for f in openmp cmake; do
    curl -sfLO "https://github.com/llvm/llvm-project/releases/download/llvmorg-$LLVM_OPENMP_VERSION/$f-$LLVM_OPENMP_VERSION.src.tar.xz"
    tar xf "$f-$LLVM_OPENMP_VERSION.src.tar.xz"
  done
  rm -rf cmake && mv "cmake-$LLVM_OPENMP_VERSION.src" cmake
  cmake -S "openmp-$LLVM_OPENMP_VERSION.src" -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$W/omp/install" \
    -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0 -DLIBOMP_INSTALL_ALIASES=OFF "-DCMAKE_IGNORE_PREFIX_PATH=$IGNORE"
  cmake --build build && cmake --install build
fi

# libraries
if [ ! -x "$W/vcpkg/vcpkg" ]; then
  if [ ! -d "$W/vcpkg/.git" ]; then          # the folder may already hold downloads kept from an earlier run
    git init -q "$W/vcpkg" && git -C "$W/vcpkg" remote add origin https://github.com/microsoft/vcpkg && git -C "$W/vcpkg" fetch -q origin
  fi
  git -C "$W/vcpkg" checkout -q "$VCPKG_COMMIT" && "$W/vcpkg/bootstrap-vcpkg.sh" -disableMetrics
fi
"$W/vcpkg/vcpkg" install --x-manifest-root="$HERE" --overlay-triplets="$HERE/triplets" --triplet=$TRIPLET --x-install-root="$W/installed"

# COLMAP
[ -d "$W/colmap/.git" ] || git clone -q --depth 1 --branch "$COLMAP_TAG" https://github.com/colmap/colmap "$W/colmap"
rm -rf "$W/colmap/src/thirdparty/SiftGPU" "$W/colmap/src/thirdparty/LSD"      # not built and not passed on
for p in "$HERE"/patches/*.patch; do      # apply each patch once
  git -C "$W/colmap" apply --reverse --check "$p" 2>/dev/null || git -C "$W/colmap" apply "$p"
done
cmake -S "$W/colmap" -B "$W/build" -G Ninja $(tr '\n' ' ' < "$HERE/cmake-options.txt") \
  -DCMAKE_TOOLCHAIN_FILE="$W/vcpkg/scripts/buildsystems/vcpkg.cmake" -DVCPKG_INSTALLED_DIR="$W/installed" \
  -DVCPKG_TARGET_TRIPLET=$TRIPLET -DVCPKG_OVERLAY_TRIPLETS="$HERE/triplets" "-DCMAKE_IGNORE_PREFIX_PATH=$IGNORE" \
  -DOpenMP_ROOT="$W/omp/install" -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0
cmake --build "$W/build" --target colmap_main

# the sources that CMake fetched (faiss, PoseLib), without their build folders
rm -rf "$W/build/_deps-src"; mkdir -p "$W/build/_deps-src"; for d in "$W"/build/_deps/*-src; do cp -R "$d" "$W/build/_deps-src/"; done

# package
P="$OUT/colmap"; rm -rf "$P"; mkdir -p "$P/bin" "$P/lib"
cp "$W/build/src/colmap/exe/colmap" "$P/bin/"; cp "$W/omp/install/lib/libomp.dylib" "$P/lib/"
for r in $(otool -l "$P/bin/colmap" | awk '/LC_RPATH/{f=1} f&&/ path /{print $2; f=0}'); do install_name_tool -delete_rpath "$r" "$P/bin/colmap"; done
install_name_tool -add_rpath @executable_path/../lib "$P/bin/colmap"
strip -x "$P/bin/colmap"; codesign --force --sign - "$P/bin/colmap"
python3 "$HERE/../tools/collect_licenses.py" "$P" --installed "$W/installed/$TRIPLET" --colmap "$W/colmap" --deps "$W/build/_deps" --downloads "$W/vcpkg/downloads" \
  --extra "llvm-openmp=$W/omp/openmp-$LLVM_OPENMP_VERSION.src/LICENSE.TXT" \
  --extra "llvm-openmp-ittnotify=$W/omp/openmp-$LLVM_OPENMP_VERSION.src/runtime/src/thirdparty/ittnotify/LICENSE.txt" \
  --command "colmap/build-macos.sh <work folder> <output folder>, run in an empty work folder"
"$W/vcpkg/vcpkg" list --x-install-root="$W/installed" > "$P/licenses/_library-versions.txt"
env -i "$P/bin/colmap" help | head -1

# source of everything that went into the program
"$W/vcpkg/vcpkg" list --x-install-root="$W/installed" > "$W/installed-list.txt"
python3 "$HERE/../tools/collect_sources.py" "$OUT/hs-colmap-aarch64-apple-darwin-source.tar" --vcpkg "$W/vcpkg" --installed-list "$W/installed-list.txt" --versioned "$W/vcpkg/buildtrees/versioning_/versions" \
  --tree "colmap=$W/colmap" --tree "colmap-fetched=$W/build/_deps-src" \
  --file "$W/omp/openmp-$LLVM_OPENMP_VERSION.src.tar.xz" --file "$W/omp/cmake-$LLVM_OPENMP_VERSION.src.tar.xz" --note "$HERE/SOURCE-NOTE.txt"
