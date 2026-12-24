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

OWN = re.compile(r"permission is hereby granted|redistribution and use in source|permission to use, copy, modify|independent jpeg group", re.I)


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


def ffmpeg(build: Path, out: Path):
    src = set()
    for d in build.rglob("*.d"):
        for tok in d.read_text(encoding="utf-8", errors="replace").replace("\\\n", " ").split():
            p = Path(tok.rstrip(":"))
            if p.suffix.lower() in (".c", ".h", ".s", ".asm", ".m", ".inc") and not p.is_absolute():
                src.add(p.as_posix().removeprefix("./"))
    found = []
    for rel in sorted(src):
        f = build / rel
        if f.is_file() and rel.startswith("lib") and OWN.search(f.read_text(encoding="utf-8", errors="replace")):
            found.append((rel, header(f)))
    if not found or len(src) < 500:
        sys.exit(f"too few source files seen in the build ({len(src)}, {len(found)} with a notice): are the .d files there?")
    lines = ["Notices in FFmpeg source files", "=" * 30, "",
             "The files below were compiled into these libraries and carry a license text of their own, shown as it is in the file.",
             "", "This software is based in part on the work of the Independent JPEG Group.", ""]
    for rel, text in found:
        lines += ["", "-" * 100, rel, "-" * 100, "", text]
    out.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    print(f"{out.name}: {len(found)} of {len(src)} compiled source files carry a notice of their own")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "ffmpeg":
        ffmpeg(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit(__doc__)
