#!/usr/bin/env python3
"""Check an installed PyAV: which FFmpeg it carries and that it reads what it should (and nothing it should not)."""
import sys
from pathlib import Path

import av
import av.codec

T = Path(__file__).resolve().parent.parent / "media" / "test"
meta = av.library_meta["libavcodec"] if hasattr(av, "library_meta") else __import__("av._core", fromlist=["x"]).library_meta["libavcodec"]
print("PyAV", av.__version__, "|", meta["license"])
print(meta["configuration"])
bad = 0
if "LGPL" not in meta["license"] or "--enable-gpl" in meta["configuration"] or "--enable-nonfree" in meta["configuration"]:
    print("FAILED: not an LGPL build"); bad += 1
for name in ("hevc", "vvc", "evc", "lcevc", "libx264", "libx265", "libmp3lame"):
    for mode in "rw":
        try:
            av.codec.Codec(name, mode)
            print(f"FAILED: codec {name} ({mode}) is present"); bad += 1
        except Exception:  # noqa: BLE001
            pass
for name in ("h264", "mjpeg", "prores", "vp9", "mpeg4", "mpeg2video", "dnxhd"):
    try:
        av.codec.Codec(name, "r")
    except Exception:  # noqa: BLE001
        print(f"FAILED: decoder {name} is missing"); bad += 1
with av.open(str(T / "h264.mp4")) as c:
    n = sum(1 for _ in c.decode(c.streams.video[0]))
    print("h264.mp4 frames:", n); bad += n != 60
with av.open(str(T / "hevc.mov")) as c:
    st = next(s for s in c.streams if s.type == "video")
    print("hevc.mov: stream found, decoder:", st.codec_context); bad += st.codec_context is not None
sys.exit(1 if bad else 0)
