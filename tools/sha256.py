#!/usr/bin/env python3
"""Write <file>.sha256 next to each file, in the format of shasum, with LF line ends on every system.

    python tools/sha256.py <file> [<file> ...]        (patterns such as wheel/*.whl are expanded)
"""
import glob
import hashlib
import sys
from pathlib import Path

for pat in sys.argv[1:]:
    for f in sorted(glob.glob(pat)) or sys.exit(f"no file matches {pat}"):
        h = hashlib.sha256()
        with open(f, "rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
        Path(f + ".sha256").write_bytes(f"{h.hexdigest()}  {Path(f).name}\n".encode())
        print(h.hexdigest(), Path(f).name)
