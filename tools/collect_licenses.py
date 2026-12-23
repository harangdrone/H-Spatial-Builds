#!/usr/bin/env python3
"""Copy the license text of every component of a build into <package>/licenses and write BUILD-INFO.txt.

    collect_licenses.py <package> --installed <vcpkg installed/triplet> --colmap <source> --deps <build/_deps> [--extra name=file ...]
"""
import argparse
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
for f in ("LGPL-2.1.txt", "LGPL-NOTICE.txt"):         # full text of the LGPL and which parts it covers
    shutil.copyfile(Path(__file__).resolve().parent.parent / "licenses" / f, out / f)
    n += 1
for e in a.extra:
    name, f = e.split("=", 1)
    shutil.copyfile(f, out / f"{name}.txt")
    n += 1

here = Path(__file__).resolve().parent.parent
rev = subprocess.run(["git", "-C", str(here), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
info = ["Built by https://github.com/harangdrone/H-Spatial-Builds" + (f" at commit {rev}" if rev else ""), ""]
info += ["[colmap/versions.env]", (here / "colmap/versions.env").read_text().strip(), ""]
info += ["[colmap/cmake-options.txt]", (here / "colmap/cmake-options.txt").read_text().strip(), ""]
info += ["Patches applied to the COLMAP source: " + ", ".join(p.name for p in sorted((here / "colmap/patches").glob("*.patch"))),
         "Libraries and their versions: licenses/_library-versions.txt", ""]
(Path(a.package) / "BUILD-INFO.txt").write_text("\n".join(info), encoding="utf-8")
print(f"{n} license files")
if n < 20:
    sys.exit("too few license files")
