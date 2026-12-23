# H-Spatial Builds

Build scripts for the third-party engines that [H-Spatial Studio](https://github.com/harangdrone/H-SpatialStudio) runs.
Each engine is built from its public source with a fixed set of options, and a check runs before anything is uploaded.

| Folder | What it builds | Platforms |
|---|---|---|
| `colmap/` | [COLMAP](https://github.com/colmap/colmap) command-line program | Windows x64, macOS arm64 |

## COLMAP

- Source: the COLMAP release named in `colmap/versions.env`, with the patches in `colmap/patches/` (build system only).
- Options: `colmap/cmake-options.txt`. The graphical interface, OpenGL, CUDA, CGAL, LSD, ONNX and the download of
  model files are switched off. Feature extraction and matching run on the CPU.
- Libraries: built from source with [vcpkg](https://github.com/microsoft/vcpkg) at the commit in `colmap/versions.env`,
  from the list in `colmap/vcpkg.json`, and linked statically. SuiteSparse is built with its default modules only.
- Each package contains `BUILD-INFO.txt`, the license text of every component in `licenses/`, and the list of library
  versions in `licenses/_library-versions.txt`.

Build it yourself:

```
colmap/build-macos.sh <work folder> <output folder>        # macOS, Apple silicon
colmap\build-windows.ps1 <work folder> <output folder>     # Windows, Visual Studio 2022
python tools/check_bundle.py --licenses <output folder>/colmap
```

## Check

`tools/check_bundle.py` looks at every native file of a build. It fails when a library is not on its list of reviewed
libraries, when a file carries the marker of a component that is not on that list, or when the license texts are missing.
The workflows upload a package only after this check passes.

## Licenses

The scripts in this repository are under the Apache License 2.0 (`LICENSE`). The programs they build keep their own
licenses: COLMAP is BSD-3-Clause, and the libraries it links are under BSD, MIT, Apache-2.0, Boost, zlib, MPL-2.0 and
LGPL terms. The exact texts ship inside each package.
