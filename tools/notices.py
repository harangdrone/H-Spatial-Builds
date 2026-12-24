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
# A compiled file whose header puts it under the GNU General Public License (not the Lesser one) stops the build.
GPL_ONLY = re.compile(r"GNU General Public License")
NOT_GPL = re.compile(r"Lesser|Library General")
GPL_OK = {"libavutil/macos_kperf.h"}                      # only its declarations are included; the code behind them is not built


def header(path: Path):
    """The comments at the top of a source file up to the first line of code, and later comments with a license text."""
    lines = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").split("\n")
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


def no_code(source: Path):
    """True when the object file built from this source defines no symbol (assembly whose contents are all switched off)."""
    import subprocess
    obj = source.with_suffix(".o")
    if not obj.is_file():
        return False
    r = subprocess.run(["nm", str(obj)], capture_output=True, text=True)
    if r.returncode != 0:
        return False
    return not any(len(ln.split()) >= 2 and ln.split()[-2] in "TDRBSCW" for ln in r.stdout.splitlines())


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
        text = f.read_text(encoding="utf-8", errors="replace")
        if GPL_ONLY.search(text[:8000]) and not NOT_GPL.search(text[:8000]) and rel not in GPL_OK:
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
    out.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    print(f"{out.name}: {len(found)} of {len(src)} compiled source files carry a notice of their own")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "ffmpeg":
        ffmpeg(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit(__doc__)
