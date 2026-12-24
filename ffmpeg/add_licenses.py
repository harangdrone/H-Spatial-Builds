#!/usr/bin/env python3
"""Put the FFmpeg license texts and build notes inside a PyAV wheel (av/ffmpeg-licenses), so they travel with the libraries.

    python ffmpeg/add_licenses.py <wheel> <folder with the texts> <output folder>
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

whl, lic, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
if not (lic / "FILE-NOTICES.txt").is_file():
    sys.exit("FILE-NOTICES.txt is missing from the license folder: run tools/notices.py ffmpeg <build folder> first")
with tempfile.TemporaryDirectory() as t:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "wheel"])
    subprocess.check_call([sys.executable, "-m", "wheel", "unpack", str(whl), "-d", t])
    root = next(Path(t).iterdir())
    shutil.copytree(lic, root / "av" / "ffmpeg-licenses")
    subprocess.check_call([sys.executable, "-m", "wheel", "pack", str(root), "-d", str(out)])
print(*[p.name for p in out.glob("*.whl")])
