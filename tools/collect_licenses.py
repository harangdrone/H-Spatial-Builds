#!/usr/bin/env python3
"""Copy the license text of every component of a build into <package>/licenses and write BUILD-INFO.txt.

    collect_licenses.py <package> --installed <vcpkg installed/triplet> --colmap <source> --deps <build/_deps> [--extra name=file ...]
"""
import argparse
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("package")
ap.add_argument("--installed")
ap.add_argument("--colmap")
ap.add_argument("--deps")
ap.add_argument("--extra", action="append", default=[])
ap.add_argument("--command", action="append", default=[])
ap.add_argument("--also", action="append", default=[], help="a line about another program in the package, for BUILD-INFO.txt")
ap.add_argument("--downloads", help="vcpkg downloads folder (for notices that vcpkg does not install)")
a = ap.parse_args()

out = Path(a.package) / "licenses"
out.mkdir(parents=True, exist_ok=True)
n = 0
if a.installed:
    for c in sorted(Path(a.installed, "share").glob("*/copyright")):
        if c.parent.name.startswith("vcpkg-"):
            continue
        shutil.copyfile(c, out / f"{c.parent.name}.txt")
        n += 1
if a.colmap:
    src = Path(a.colmap)
    shutil.copyfile(src / "COPYING.txt", out / "colmap.txt")
    for d in ("VLFeat", "PoissonRecon"):              # the bundled libraries that this build compiles
        shutil.copyfile(src / "src/thirdparty" / d / "LICENSE", out / f"colmap-thirdparty-{d}.txt")
    n += 3
if a.deps:
    for d in sorted(Path(a.deps).glob("*-src")):
        for f in d.iterdir():
            if f.is_file() and re.match(r"(licen[sc]e|copying|notice|thirdpartynotices)", f.name, re.I):
                shutil.copyfile(f, out / f"{d.name[:-4]}-{f.name}")
                n += 1
for f in ("LGPL-2.1.txt", "LGPL-NOTICE.txt", "faiss-adapted-code.txt"):    # full text of the LGPL and which parts it covers; projects that faiss names in its sources
    shutil.copyfile(Path(__file__).resolve().parent.parent / "licenses" / f, out / f)
    n += 1
if (out / "openblas.txt").is_file():                  # OpenBLAS also carries the notice of GotoBLAS2
    import tarfile
    arcs = sorted(Path(a.downloads or ".").glob("*OpenBLAS*.tar.gz"))
    if not arcs:
        sys.exit("the OpenBLAS source archive is missing: cannot add GotoBLAS_00License.txt")
    with tarfile.open(arcs[-1]) as t:
        m = next((x for x in t if x.name.endswith("/GotoBLAS_00License.txt")), None)
        if m is None:
            sys.exit("GotoBLAS_00License.txt is not in the OpenBLAS source archive")
        (out / "openblas-GotoBLAS_00License.txt").write_bytes(t.extractfile(m).read())
    n += 1
# Notices that are in the sources and that vcpkg does not install. A source that is there without the file stops the build.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from notices import comment_at, header, read  # noqa: E402
import tarfile  # noqa: E402
# archive name pattern, member path ending, output name, and what to take: True = the whole file, False = the comment at the
# top of the file, a text = that comment and the comment that contains this text
IN_ARCHIVES = [
    ("*OpenColorIO*.tar.gz", "/THIRD-PARTY.md", "opencolorio-THIRD-PARTY.md", True),
    ("*OpenColorIO*.tar.gz", "/ext/sampleicc/src/include/icProfileHeader.h", "opencolorio-sampleicc-icProfileHeader.h.txt", False),
    ("libtiff-*.tar.gz", "/libtiff/tif_luv.c", "tiff-tif_luv.c.txt", False),
    ("libtiff-*.tar.gz", "/libtiff/tif_hash_set.c", "tiff-tif_hash_set.c.txt", False),
    ("*openexr*.tar.gz", "/PATENTS", "openexr-PATENTS.txt", True),
    ("clapack-*.tgz", "/F2CLIBS/libf2c/Notice", "clapack-libf2c-Notice.txt", True),
    ("*OpenColorIO*.tar.gz", "/src/OpenColorIO/fileformats/FileFormatCDL.cpp", "opencolorio-FileFormatCDL.cpp.txt", False),
    ("*OpenImageIO*.tar.gz", "/src/cineon.imageio/libcineon/ElementReadStream.cpp", "openimageio-libcineon-ElementReadStream.cpp.txt", False),
    ("*OpenImageIO*.tar.gz", "/src/include/OpenImageIO/fmath.h", "openimageio-fmath.h.txt", False),
    ("libtiff-*.tar.gz", "/libtiff/tif_lzma.c", "tiff-tif_lzma.c.txt", False),
    ("libtiff-*.tar.gz", "/libtiff/tif_fax3.h", "tiff-tif_fax3.h.txt", "Cringle"),
    ("libtiff-*.tar.gz", "/libtiff/tif_ojpeg.c", "tiff-tif_ojpeg.c.txt", False),
    ("*openexr*.tar.gz", "/src/lib/OpenEXR/ImfFloatVectorAttribute.h", "openexr-ImfFloatVectorAttribute.h.txt", False),
    ("*openexr*.tar.gz", "/src/lib/OpenEXR/ImfPxr24Compressor.cpp", "openexr-ImfPxr24Compressor.cpp.txt", False),
    ("*openexr*.tar.gz", "/src/lib/OpenEXR/ImfOptimizedPixelReading.h", "openexr-ImfOptimizedPixelReading.h.txt", False),
    ("facebook-zstd-*.tar.gz", "/lib/common/threading.h", "zstd-threading.h.txt", False),
    ("*OpenJPH*.tar.gz", "/src/core/others/ojph_arch.cpp", "openjph-ojph_arch.cpp.txt", False),
    ("*SuiteSparse*.tar.gz", "/COLAMD/Include/colamd.h", "suitesparse-colamd.h.txt", False),
]
if sys.platform == "win32":                             # compiled only by the Windows build
    IN_ARCHIVES += [
        ("*GKlib*.tar.gz", "/include/gk_ms_stdint.h", "gklib-gk_ms_stdint.h.txt", False),
        ("google-glog-*.tar.gz", "/src/windows/dirent.h", "glog-windows-dirent.h.txt", False),
    ]
if a.downloads:
    import tempfile
    for pattern, ending, name, whole in IN_ARCHIVES:
        arcs = sorted(Path(a.downloads).glob(pattern))
        if not arcs:
            continue                                      # this library is not part of the build on this platform
        with tarfile.open(arcs[-1]) as t:
            m = next((x for x in t if x.name.endswith(ending) and x.isfile()), None)
            if m is None:
                sys.exit(f"{ending} is not in {arcs[-1].name}")
            data = t.extractfile(m).read()
        if whole is not True:
            with tempfile.TemporaryDirectory() as td:
                f = Path(td) / Path(ending).name
                f.write_bytes(data)
                text = f"The comment at the top of {ending.lstrip('/')}:\n\n" + header(f) + "\n"
                if whole:
                    text += f"\n[the comment in the same file that names {whole}]\n\n" + comment_at(f, whole) + "\n"
                data = text.encode("utf-8")
        (out / name).write_bytes(data)
        n += 1
if a.colmap:
    for d, f in (("VLFeat", "random.c"), ("PoissonRecon", "Ply.h"), ("PoissonRecon", "MAT.h")):
        (out / f"colmap-thirdparty-{d}-{f}.txt").write_text(
            f"The comments with a notice in src/thirdparty/{d}/{f}:\n\n" + header(Path(a.colmap) / "src/thirdparty" / d / f) + "\n", encoding="utf-8")
        n += 1
    owners = {}                                           # the copyright lines of the PoissonRecon sources, with the files that carry them
    for f in sorted((Path(a.colmap) / "src/thirdparty/PoissonRecon").iterdir()):
        if f.is_file() and f.suffix in (".h", ".cpp", ".inl", ".cc", ".c"):
            for m in re.finditer(r"^.*Copyright \(c\).*$", read(f), re.M | re.I):
                owners.setdefault(m.group(0).strip(), []).append(f.name)
    if len(owners) < 5:
        sys.exit("the copyright lines of src/thirdparty/PoissonRecon were not found")
    (out / "colmap-thirdparty-PoissonRecon-copyright-lines.txt").write_text(
        "The copyright lines in the files of src/thirdparty/PoissonRecon, with the files that carry them. The license text of\n"
        "these files is in colmap-thirdparty-PoissonRecon-MAT.h.txt.\n\n"
        + "\n".join(f"{line}\n    {', '.join(files)}" for line, files in sorted(owners.items())) + "\n", encoding="utf-8")
    (out / "colmap-string.cc-StringAppendV.txt").write_text(
        "The comment above StringAppendV in src/colmap/util/string.cc:\n\n"
        + comment_at(Path(a.colmap) / "src/colmap/util/string.cc", r"borrowed from Google") + "\n", encoding="utf-8")
    kept = Path(__file__).resolve().parent.parent / "licenses"   # texts of projects whose code COLMAP adapted: see colmap-upstream-SOURCE.txt
    for f, name in (("opengv-License.txt", "colmap-adapted-opengv-License.txt"), ("theia-license.txt", "colmap-adapted-theia-license.txt"),
                    ("colmap-upstream-SOURCE.txt", "colmap-upstream-SOURCE.txt")):
        shutil.copyfile(kept / f, out / name)
    if sys.platform == "win32":
        shutil.copyfile(kept / "dirent-LICENSE.txt", out / "glog-windows-dirent-LICENSE.txt")
    n += 5
for e in a.extra:
    name, f = e.split("=", 1)
    shutil.copyfile(f, out / f"{name}.txt")
    n += 1

here = Path(__file__).resolve().parent.parent


def sh(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


if sh("git", "-C", str(here), "status", "--porcelain", "--untracked-files=no"):
    sys.exit("the build scripts have changes that are not committed")
rev = sh("git", "-C", str(here), "rev-parse", "HEAD")
env = ["System: " + platform.platform(), "Python: " + sys.version.split()[0], "CMake: " + (sh("cmake", "--version").splitlines() or [""])[0]]
if sys.platform == "darwin":
    env += ["Xcode: " + " ".join(sh("xcodebuild", "-version").split()), "macOS SDK: " + sh("xcrun", "--show-sdk-version"),
            "Compiler: " + (sh("cc", "--version").splitlines() or [""])[0]]
info = ["Built from https://github.com/harangdrone/H-Spatial-Builds at commit " + rev, ""]
info += ["[build environment]"] + env + [""]
info += ["[commands]"] + (a.command or ["see colmap/build-macos.sh and colmap/build-windows.ps1 at this commit"]) + [""]
info += ["[colmap/versions.env]", (here / "colmap/versions.env").read_text().strip(), ""]
info += ["[colmap/cmake-options.txt]", (here / "colmap/cmake-options.txt").read_text().strip(), ""]
if a.also:
    info += ["[other programs in this package]"] + a.also + [""]
info += ["Patches applied to the COLMAP source: " + ", ".join(p.name for p in sorted((here / "colmap/patches").glob("*.patch"))),
         "Libraries and their versions: licenses/_library-versions.txt", ""]
(Path(a.package) / "BUILD-INFO.txt").write_text("\n".join(info), encoding="utf-8")
print(f"{n} license files")
if n < 20:
    sys.exit("too few license files")
