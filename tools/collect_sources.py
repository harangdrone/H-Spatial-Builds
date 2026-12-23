#!/usr/bin/env python3
"""Put the source of everything in a build into one tar file, made in the same job that built the binaries.

    collect_sources.py <out.tar> [--vcpkg <vcpkg folder>] [--installed-list <vcpkg list output>] [--tree name=<folder> ...]
                       [--file <file> ...] [--note <text file>]

  --vcpkg           copies downloads/ (the source archives vcpkg fetched; archives of build tools are left out and listed),
                    the ports/ folder of every installed library, triplets/ and the vcpkg commit
  --tree name=dir   adds a source folder (without .git) as <name>/
  --file            adds a file to files/
The scripts of this repository at the current commit are always added as h-spatial-builds/.

    collect_sources.py --fix <existing.tar> <out.tar>

rewrites an archive made earlier with the rules of STRIP below (files that may not be passed on are taken out of a
source archive); everything else is copied unchanged.
"""
import argparse
import hashlib
import re
import subprocess
import sys
import tarfile
from pathlib import Path

TOOLS = re.compile(r"^(cmake-|ninja|portablegit|strawberry|7z|nasm-|yasm|python-.*embed|powershell|pwsh|vswhere|jom|nuget|gperf|doxygen|"
                   r"win_flex|msys2|.*\.pkg\.tar\.|.*\.msi$|.*\.exe$|.*\.part$)", re.I)

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--vcpkg")
ap.add_argument("--installed-list")
ap.add_argument("--versioned", help="vcpkg buildtrees/versioning_/versions: the port recipes of the versions that were built")
ap.add_argument("--tree", action="append", default=[])
ap.add_argument("--file", action="append", default=[])
ap.add_argument("--note")
FIX = len(sys.argv) == 4 and sys.argv[1] == "--fix"
a = None if FIX else ap.parse_args()
here = Path(__file__).resolve().parent.parent
notes, count = [], 0


# Files that are taken out of a downloaded source archive before it is passed on, with the reason.
STRIP = {
    "clapack-3.2.1.tgz": dict(
        url="https://www.netlib.org/clapack/clapack-3.2.1-CMAKE.tgz", drop=("INSTALL/psfig.tex",),
        why="a TeX macro file of the documentation whose notice allows distribution for non-commercial purposes only; the build does not use it"),
}
NEVER = re.compile(r"(^|/)psfig\.tex$", re.I)          # must not be inside any source archive of the bundle


def stripped(name, data):
    """The archive without the files named in STRIP, and the note for the README."""
    import gzip
    import io
    rule, out, gone = STRIP[name], io.BytesIO(), []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as src, gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w", format=src.format or tarfile.GNU_FORMAT) as dst:
        for m in src:
            if any(m.name.endswith("/" + d) or m.name == d for d in rule["drop"]):
                gone.append(m.name)
                continue
            dst.addfile(m, src.extractfile(m) if m.isfile() else None)
    if len(gone) != len(rule["drop"]):
        sys.exit(f"{name}: expected to take out {rule['drop']}, found {gone}")
    new = out.getvalue()
    note = [f"    {name} is NOT the original download: {', '.join(gone)} was taken out ({rule['why']}).",
            f"      original: {rule['url']}  sha256 {hashlib.sha256(data).hexdigest()}",
            f"      this file: sha256 {hashlib.sha256(new).hexdigest()}  ({len(new)} bytes). Its checksum differs from the SHA512 in",
            f"      vcpkg/ports/{name.split('-')[0]}/portfile.cmake; to build with vcpkg, fetch the original from the address above."]
    return new, note


def inner_names(name, data):
    """Member names of a source archive (empty when it is not an archive)."""
    import io
    import zipfile
    try:
        if name.lower().endswith(".zip"):
            return zipfile.ZipFile(io.BytesIO(data)).namelist()
        if re.search(r"\.(tar\.(gz|xz|bz2)|tgz|tar)$", name, re.I):
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as t:
                return t.getnames()
    except Exception as e:  # noqa: BLE001
        sys.exit(f"cannot read the source archive {name}: {e}")
    return []


def add_bytes(tar, arcname, data):
    import io
    ti = tarfile.TarInfo(arcname)
    ti.size, ti.mode = len(data), 0o644
    tar.addfile(ti, io.BytesIO(data))


def fix(old, new):
    notes = []
    with tarfile.open(old) as src, tarfile.open(new, "w") as dst:
        readme = None
        for m in src:
            base = m.name.rsplit("/", 1)[-1]
            if m.name == "README.txt":
                readme = src.extractfile(m).read().decode("utf-8")
                continue
            if m.isfile() and m.name.startswith("vcpkg/downloads/"):
                data = src.extractfile(m).read()
                if base in STRIP:
                    data, note = stripped(base, data)
                    notes += note
                bad = [n for n in inner_names(base, data) if NEVER.search(n)]
                if bad:
                    sys.exit(f"{base} contains a file that must not be passed on: {bad[0]}")
                add_bytes(dst, m.name, data)
                continue
            dst.addfile(m, src.extractfile(m) if m.isfile() else None)
        if readme is None:
            sys.exit("no README.txt in the archive")
        for base in STRIP:                                # the old line of the stripped archive carries the checksum of the original
            readme = re.sub(rf"^    [0-9a-f]{{64}}  {re.escape(base)}  \(\d+ bytes\)\n", "", readme, flags=re.M)
        mark = "  archives of build tools, not included:"
        if notes and mark not in readme:
            sys.exit("cannot place the note in README.txt")
        readme = readme.replace(mark, "\n".join(notes) + "\n" + mark) if notes else readme
        add_bytes(dst, "README.txt", readme.encode("utf-8"))
    print(f"{new}: {Path(new).stat().st_size // 1048576} MB, {len(notes) // 4} archive(s) changed")


def sha(f):
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def plain(ti):                      # no owner names of the build machine in the archive
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = ""
    return ti


def port_version(d):                # "version#port-version" of a port folder, as vcpkg list prints it
    import json
    j = json.loads((d / "vcpkg.json").read_text(encoding="utf-8"))
    v = next(j[k] for k in ("version", "version-semver", "version-date", "version-string") if k in j)
    return f"{v}#{j['port-version']}" if j.get("port-version") else v


def skip_tools(ti):                 # vcpkg/scripts without downloaded tool binaries and without vcpkg's own test recipes
    return None if re.search(r"\.(exe|dll|zip|7z|msi)$|/scripts/test_ports(/|$)", ti.name, re.I) else plain(ti)


def skip_git(ti):
    return None if "/.git/" in ti.name + "/" or ti.name.endswith("/.git") else plain(ti)


if FIX:
    fix(sys.argv[2], sys.argv[3])
    sys.exit(0)

with tarfile.open(a.out, "w") as tar:
    rev = subprocess.run(["git", "-C", str(here), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    for f in subprocess.run(["git", "-C", str(here), "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines():
        tar.add(here / f, f"h-spatial-builds/{f}", filter=plain)
    notes += [f"h-spatial-builds/  the build scripts, https://github.com/harangdrone/H-Spatial-Builds at commit {rev}", ""]
    if a.vcpkg:
        v = Path(a.vcpkg)
        vrev = subprocess.run(["git", "-C", str(v), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        notes += [f"vcpkg/  from https://github.com/microsoft/vcpkg at commit {vrev}",
                  "vcpkg/downloads/  the source archives that vcpkg fetched for this build (sha256, name, size):"]
        left = []
        for f in sorted((v / "downloads").iterdir()):
            if not f.is_file():
                continue
            if TOOLS.match(f.name):
                left.append(f.name)
                continue
            data = f.read_bytes()
            if f.name in STRIP:
                data, note = stripped(f.name, data)
                notes += note
            else:
                notes.append(f"    {hashlib.sha256(data).hexdigest()}  {f.name}  ({len(data)} bytes)")
            bad = [n for n in inner_names(f.name, data) if NEVER.search(n)]
            if bad:
                sys.exit(f"{f.name} contains a file that must not be passed on: {bad[0]}")
            add_bytes(tar, f"vcpkg/downloads/{f.name}", data)
            count += 1
        notes += ["  archives of build tools, not included:"] + [f"    {n}" for n in left]
        names, built = set(), {}
        if a.installed_list:
            for line in Path(a.installed_list).read_text(encoding="utf-8-sig", errors="replace").splitlines():
                m = re.match(r"([a-z0-9][a-z0-9+_.-]*?)(\[[^\]]*\])?:", line.strip())
                if m:
                    names.add(m.group(1))
                    w = line.split()
                    if not m.group(2) and len(w) > 1 and re.match(r"[0-9a-z]", w[1]):
                        built[m.group(1)] = w[1]              # version#port-version as vcpkg lists it
        vers = Path(a.versioned) if a.versioned else None
        for n in sorted(names):
            used = [d for d in sorted((vers / n).iterdir()) if d.is_dir() and port_version(d) == built.get(n)] if vers and (vers / n).is_dir() else []
            if vers and len(used) != 1:
                sys.exit(f"cannot tell which recipe of {n} {built.get(n)} was built ({len(used)} found in {vers})")
            src = used[0] if used else v / "ports" / n          # the recipe of the version that was built
            if src.is_dir():
                tar.add(src, f"vcpkg/ports/{n}", filter=plain)
        tar.add(v / "triplets", "vcpkg/triplets", filter=plain)
        tar.add(v / "scripts", "vcpkg/scripts", filter=skip_tools)
        tar.add(v / "LICENSE.txt", "vcpkg/LICENSE.txt", filter=plain)
        notes += [f"vcpkg/ports/  the build recipes and patches of the {len(names)} libraries of this build, each in the version that was built",
                  "vcpkg/scripts/, vcpkg/LICENSE.txt  the vcpkg build scripts and its license", ""]
        if count < 20:
            sys.exit("the vcpkg downloads folder holds too few source archives")
    for t in a.tree:
        name, d = t.split("=", 1)
        if not Path(d).is_dir():
            sys.exit(f"missing source folder: {d}")
        tar.add(d, name, filter=skip_git)
        notes.append(f"{name}/  source folder as used by the build")
    for f in a.file:
        tar.add(f, f"files/{Path(f).name}", filter=plain)
        notes.append(f"files/{Path(f).name}  sha256 {sha(f)}")
    if a.note:
        notes += ["", Path(a.note).read_text(encoding="utf-8")]
    # sources that must not be passed on: stop instead of publishing them
    # objc2 and its sibling crates are not to be passed on as source (see their LICENSE.md); name their crates.io address instead.
    banned = re.compile(r"(^|/)(SiftGPU|LSD)(/|$)|x264|x265|libde265|libheif|/CHOLMOD/(Supernodal|MatrixOps|Modify|GPU)/$"
                        r"|(^|/)(objc2|block2|dispatch2)(-[a-z-]+)?-\d+\.\d+", re.I)
    bad = [m.name for m in tar.getmembers() if banned.search(m.name)]
    if bad:
        sys.exit("sources that must not be in the archive: " + ", ".join(bad[:5]))
    readme = Path(a.out).with_suffix(".README.txt")
    readme.write_text("Source of this build\n====================\n\n" + "\n".join(notes) + "\n", encoding="utf-8")
    tar.add(readme, "README.txt", filter=plain)
print(f"{a.out}: {Path(a.out).stat().st_size // 1048576} MB, {count} vcpkg archives")
