#!/usr/bin/env python3
"""Notices that are written in source files rather than in a license file.

    python tools/notices.py ffmpeg <build folder> <output file>

For FFmpeg it reads the dependency files of the build (*.d), so it sees exactly the source files, headers and templates that
were compiled, and writes the comment at the top of each one that carries a license text of its own (MIT, ISC, BSD, Boost,
Independent JPEG Group), followed by further such comments in the same file.
"""
import re
import sys
from pathlib import Path

OWN = re.compile(r"permission is hereby granted|redistribution and use in source|permission to use, copy, modify|independent jpeg group|"
                 r"freely redistributable|permission is granted to anyone|distributed under the \(new\) bsd license", re.I)
# These libraries are built as LGPL. A compiled file whose header names a different GNU license stops the build.
GPL_ONLY = re.compile(r"GNU General Public License|GNU GPL|GPL code")
SPDX_GPL = re.compile(r"(?<![A-Za-z])GPL-[23]\.0")
# timer.h includes it only when CONFIG_MACOS_KPERF is on; it is off in these builds (checked below)
GPL_OK = {"libavutil/macos_kperf.h": "CONFIG_MACOS_KPERF"}


def read(path: Path):
    """The text of a source file: UTF-8, or ISO-8859-1 when it is not valid UTF-8 (older files with a copyright sign)."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("iso-8859-1")


def names_gpl(text: str):
    """True when the start of a file names the GNU General Public License itself, also across line breaks and comment marks."""
    flat = re.sub(r"[\s*/;#]+", " ", text[:8000])
    return bool(GPL_ONLY.search(flat) or SPDX_GPL.search(text[:8000]))


def comment_at(path: Path, pattern: str):
    """The run of // lines, or the /* */ comment, that contains the first match of pattern."""
    lines = read(path).replace("\r\n", "\n").split("\n")
    i = next(k for k, ln in enumerate(lines) if re.search(pattern, ln))
    a = b = i
    if lines[i].lstrip().startswith("//"):
        while a > 0 and lines[a - 1].lstrip().startswith("//"):
            a -= 1
        while b < len(lines) - 1 and lines[b + 1].lstrip().startswith("//"):
            b += 1
    else:
        while a > 0 and "/*" not in lines[a]:
            a -= 1
        while b < len(lines) - 1 and "*/" not in lines[b]:
            b += 1
    return "\n".join(lines[a:b + 1])


def header(path: Path):
    """The comments at the top of a source file up to the first line of code, and later comments with a license text."""
    lines = read(path).replace("\r\n", "\n").split("\n")
    out, in_c, asm = [], False, path.suffix.lower() in (".asm",)
    for ln in lines:
        s = ln.strip()
        if asm:
            if s.startswith(";") or not s:
                out.append(ln)
                continue
            break
        if in_c:
            out.append(ln)
            in_c = "*/" not in s
            continue
        if s.startswith("/*"):
            out.append(ln)
            in_c = "*/" not in s
            continue
        if s.startswith("//") or not s:
            out.append(ln)
            continue
        break
    text = "\n".join(out).strip("\n")
    rest = "\n".join(lines[len(out):])
    more = [m.group(0) for m in re.finditer(r"/\*.*?\*/", rest, re.S) if OWN.search(m.group(0))]
    if more:
        text += "\n\n[further down in the same file]\n\n" + "\n\n".join(more)
    return text


def switched_off(build: Path, name):
    """True when config.h of the build defines the named switch as 0."""
    cfg = build / "config.h"
    return bool(name) and cfg.is_file() and re.search(rf"^#define {name} 0\s*$", cfg.read_text(encoding="utf-8", errors="replace"), re.M) is not None


def no_code(source: Path):
    """True for an assembly file whose object holds no code and no data and defines no symbol (all of it switched off)."""
    import subprocess
    obj = source.with_suffix(".o")
    if source.suffix.lower() not in (".s", ".asm") or not obj.is_file():
        return False
    try:
        size = subprocess.run(["size", str(obj)], capture_output=True, text=True)
        nm = subprocess.run(["nm", str(obj)], capture_output=True, text=True)
    except OSError:
        return False
    rows = [ln.split() for ln in size.stdout.splitlines() if ln.strip()]
    if size.returncode != 0 or nm.returncode != 0 or len(rows) != 2 or "dec" not in rows[0]:
        return False
    if rows[1][rows[0].index("dec")] != "0":
        return False
    return not any(len(ln.split()) >= 2 and ln.split()[-2].upper() in "TDRBSCW" for ln in nm.stdout.splitlines()
                   if not ln.split()[-1].startswith("ltmp"))


def ffmpeg(build: Path, out: Path):
    src = set()
    for d in build.rglob("*.d"):
        for tok in d.read_text(encoding="utf-8", errors="replace").replace("\\\n", " ").split():
            p = Path(tok.rstrip(":"))
            if p.suffix.lower() in (".c", ".h", ".s", ".asm", ".m", ".inc") and not p.is_absolute():
                src.add(p.as_posix().removeprefix("./"))
    found, gpl = [], []
    for rel in sorted(src):
        f = build / rel
        if not (f.is_file() and rel.startswith("lib")):
            continue
        text = read(f)
        if names_gpl(text) and not switched_off(build, GPL_OK.get(rel)):
            gpl.append(rel)
        if OWN.search(text):
            found.append((rel, header(f)))
    empty = [rel for rel in gpl if no_code(build / rel)]   # assembled with everything in it switched off: nothing of it is in the library
    gpl = [rel for rel in gpl if rel not in empty]
    for rel in empty:
        print(f"{rel}: compiled to an object without code (its contents are switched off by the configuration)")
    if gpl:
        sys.exit("compiled files under a license that these libraries must not contain: " + ", ".join(gpl))
    if not found or len(src) < 500:
        sys.exit(f"too few source files seen in the build ({len(src)}, {len(found)} with a notice): are the .d files there?")
    lines = ["Notices in FFmpeg source files", "=" * 30, "",
             "The files below were compiled into these libraries and carry a license text of their own, shown as it is in the file.",
             "", "This software is based in part on the work of the Independent JPEG Group.", ""]
    for rel, text in found:
        lines += ["", "-" * 100, rel, "-" * 100, "", text]
    if any("glumpy" in text.lower() for _, text in found):  # named in libswscale/filters.c with the license only by name
        glumpy = Path(__file__).resolve().parent.parent / "licenses" / "glumpy-LICENSE.txt"
        lines += ["", "-" * 100, "Glumpy: the license text (https://github.com/glumpy/glumpy, LICENSE.txt)", "-" * 100, "",
                  glumpy.read_text(encoding="utf-8").strip("\n")]
    if src & {"libavutil/sha.c", "libavutil/sha512.c"}:     # they name the BSD-licensed SHA-2 code they are based on, without its text
        gifford = Path(__file__).resolve().parent.parent / "licenses" / "gifford-sha2-LICENSE.txt"
        lines += ["", "-" * 100, "SHA-2 code by Aaron D. Gifford, which libavutil/sha.c and libavutil/sha512.c are based on: the license text",
                  "(https://github.com/openbsd/src, sys/crypto/sha2.c)", "-" * 100, "", gifford.read_text(encoding="utf-8").strip("\n")]
    out.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    print(f"{out.name}: {len(found)} of {len(src)} compiled source files carry a notice of their own")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "ffmpeg":
        ffmpeg(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit(__doc__)
