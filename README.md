# H-Spatial Builds

Build scripts for the engines and libraries that [H-Spatial Studio](https://github.com/harangdrone/H-SpatialStudio) runs.
Each engine is built from its public source with a fixed set of options, and a check runs before anything is uploaded.

| Folder | What it builds | Platforms |
|---|---|---|
| `colmap/` | [COLMAP](https://github.com/colmap/colmap) command-line program | Windows x64, macOS arm64 |
| `ffmpeg/` | [FFmpeg](https://ffmpeg.org) libraries and a [PyAV](https://github.com/PyAV-Org/PyAV) wheel that uses them | Windows x64, macOS arm64 |
| `media/` | `hs-media`, a small program of ours that reads video frames and still images through the decoders of the operating system | Windows x64, macOS arm64 |

## COLMAP

- Source: the COLMAP release named in `colmap/versions.env`, with the patches in `colmap/patches/` (small changes to the build files and, for Windows, to the COLMAP source).
- Options: `colmap/cmake-options.txt`. The graphical interface, OpenGL, CUDA, CGAL, LSD, ONNX and the download of
  model files are switched off. Feature extraction and matching run on the CPU.
- Libraries: built from source with [vcpkg](https://github.com/microsoft/vcpkg) at the commit in `colmap/versions.env`,
  from the list in `colmap/vcpkg.json`, and linked statically. SuiteSparse is built with its default modules only.
- Each package contains `BUILD-INFO.txt`, the license text of every component in `licenses/`, and the list of library
  versions in `licenses/_library-versions.txt`.
- Each build also produces `hs-colmap-<platform>-source.tar`: the COLMAP source, the source archives of every library as
  vcpkg fetched them in that build, their vcpkg ports, and these scripts.

Build it yourself:

```
colmap/build-macos.sh <work folder> <output folder>        # macOS, Apple silicon
colmap\build-windows.ps1 <work folder> <output folder>     # Windows, Visual Studio 2022
python tools/check_bundle.py --licenses <output folder>/colmap
```

## FFmpeg and PyAV

- Source: the unchanged official FFmpeg release named in `ffmpeg/versions.env` (address and checksum in `ffmpeg/build-ffmpeg.sh`).
- Options: `ffmpeg/options.txt`. No external libraries, no encoders, no muxers, no network. Only the decoders listed there
  are built. No decoder or parser for H.265 (HEVC), H.266 (VVC), EVC or LCEVC is built, and the build stops if the
  configuration enables one.
  FFmpeg reports its license for this configuration as LGPL version 2.1 or later.
- The libraries are shared libraries inside the PyAV wheel, so they can be replaced by another build of the same version.
- The wheel carries the FFmpeg license texts and the build notes in `av/ffmpeg-licenses`.

## hs-media

`media/hs-media.m` (macOS: AVFoundation, ImageIO) and `media/hs-media.cpp` (Windows: Media Foundation, Windows Imaging
Component). It contains no decoder of its own: when the operating system cannot decode a file, it stops with exit code 2
and the reason. `python media/test_media.py <program>` runs it on the small drawn clips in `media/test`.

## Check

`tools/check_bundle.py` looks at every native file of a build. It fails when a library is not on its list of reviewed
libraries (Python extension modules are checked by the package they belong to), when a file carries the marker of a
component that is not on that list, or when a required license text is missing.
The workflows upload a package only after this check passes.
With `--no-local-paths` it also fails when a file carries a path of the build machine (a home folder, the user name, a
Homebrew folder). The macOS packages are built with the same scripts from a clean checkout of a published commit, in a
work folder outside any home folder such as `/private/tmp/hsb`; `BUILD-INFO.txt` records the commit and the build environment.

## Licenses

The scripts and `hs-media` in this repository are under the Apache License 2.0 (`LICENSE`). The programs they build keep their own
licenses: COLMAP is BSD-3-Clause, and the libraries it links are under BSD, MIT, Apache-2.0, Boost, zlib, MPL-2.0 and
LGPL terms. The COLMAP package contains LGPL-2.1-or-later code: the Check, Cholesky and Partition modules of CHOLMOD, and
files from the GNU C Library inside GKlib. It is linked statically. The complete source, the patches and these scripts are
published with each release, so you can change those libraries and build the program again. No GPL module of SuiteSparse
is built. FFmpeg is LGPL-2.1-or-later and PyAV is BSD-3-Clause; the FFmpeg libraries are separate shared libraries, and
their source is published with each release as well. The exact texts ship inside each package.
