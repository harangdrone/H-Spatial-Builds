#!/usr/bin/env python3
"""Run hs-media on the files in media/test and compare what it reads with what was drawn.

    python media/test_media.py <hs-media program> [--need-hevc]

The clips are 320x240, 60 frames at 30 per second; frame i has a top band of grey level 4*i and a red block starting at x = 4*i.
Without --need-hevc, a computer whose system has no HEVC decoder must refuse the HEVC files with exit code 2 and a reason.
"""
import json
import struct
import subprocess
import sys
from pathlib import Path

exe, need = sys.argv[1], "--need-hevc" in sys.argv
T = Path(__file__).resolve().parent / "test"
HEAD = struct.Struct("<dIIII")


def run(*a):
    r = subprocess.run([exe, *map(str, a)], capture_output=True)
    return r.returncode, r.stdout, r.stderr.decode("utf-8", "replace").strip()


def records(b):
    out, i = [], 0
    while i + HEAD.size <= len(b):
        t, k, w, h, c = HEAD.unpack_from(b, i)
        i += HEAD.size
        out.append((t, k, w, h, c, b[i:i + w * h * c]))
        i += w * h * c
    assert i == len(b), "broken output"
    return out


def px(rec, x, y):
    t, k, w, h, c, d = rec
    return tuple(d[(y * w + x) * c:(y * w + x) * c + c])


def near(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


bad = 0
for name, hevc in (("h264.mp4", False), ("hevc.mov", True)):
    f = T / name
    rc, out, err = run("probe", f)
    tr = json.loads(out)["tracks"][0] if rc == 0 else None
    ok = tr and tr["width"] == 320 and tr["height"] == 240 and abs(tr["duration"] - 2) < 0.1 and abs(tr["fps"] - 30) < 0.5
    if hevc and not need and not (tr and tr["decodable"]):
        rc, out, err = run("frames", f, 0, 0, 0, 0, 1, 1.0)
        print(f"{name}: no decoder on this computer -> exit {rc}, reason: {err!r}")
        bad += not (rc == 2 and err)
        continue
    if not ok:
        print(f"{name}: probe FAILED {rc} {out[:200]!r} {err}"); bad += 1; continue
    rc, out, err = run("frames", f, 0, 0, 0, 0, 1, 0.5, 1.0, 1.5)             # frames 15, 30, 45 at full size, RGB
    rs = records(out) if rc == 0 else []
    good = len(rs) == 3
    for r, i in zip(rs, (15, 30, 45)):
        good = good and r[2:5] == (320, 240, 3) and abs(r[0] - i / 30) < 0.02
        good = good and near(px(r, 4 * i + 30, 120), (220, 60, 60), 40) and near(px(r, 300 if i < 40 else 10, 200), (40, 40, 40), 14)
        good = good and near(px(r, 160, 8), (4 * i,) * 3, 14)
    print(f"{name}: frames at times {'ok' if good else 'FAILED'} {rc} {err} {[(round(r[0], 3), r[2], r[3], r[4], px(r, 160, 8)) for r in rs]}"); bad += not good
    rc, out, err = run("frames", f, 0, 160, 120, 1, 10)                       # every 10th frame, small, grey
    rs = records(out) if rc == 0 else []
    good = len(rs) == 6 and all(r[2:5] == (160, 120, 1) for r in rs) and all(abs(px(r, 80, 4)[0] - 4 * 10 * n) <= 14 for n, r in enumerate(rs))
    print(f"{name}: every 10th frame {'ok' if good else 'FAILED'} {rc} {err} {[(round(r[0], 3), px(r, 80, 4)[0]) for r in rs]}"); bad += not good

if sys.platform == "win32":                                                  # which decoder, and each way of decoding by itself (shown, not judged:
    import os                                                                # a computer without a graphics card has no second way)
    for way in ("", "plain", "card"):
        os.environ["HS_MEDIA_DECODE"] = way
        for name in ("h264.mp4", "hevc.mov"):
            rc, out, err = run("probe", T / name)
            tr = json.loads(out)["tracks"][0] if rc == 0 else {}
            rc2, out2, err2 = run("frames", T / name, 0, 0, 0, 0, 1, 1.0)
            n = len(records(out2)) if rc2 == 0 else 0
            print(f"way {way or 'default'!r} {name}: decodable {tr.get('decodable')} card {tr.get('card')} decoder {tr.get('decoder')!r} "
                  f"hardware {tr.get('hardware')} -> frames exit {rc2}, {n} frame(s), {err2!r}")
    del os.environ["HS_MEDIA_DECODE"]

rc, out, err = run("image", T / "still.heic")                                # 700x500, quadrants red, green / blue, grey (Display P3 values)
if rc == 0:
    r = records(out)[0]
    good = r[2:5] == (700, 500, 3) and near(px(r, 175, 125), (179, 77, 77), 12) and near(px(r, 525, 375), (128, 128, 128), 12)
    print(f"still.heic: {'ok' if good else 'FAILED'} {r[2:5]} {px(r, 175, 125)} {px(r, 525, 375)}"); bad += not good
elif need:
    print(f"still.heic: FAILED {rc} {err}"); bad += 1
else:
    print(f"still.heic: no decoder on this computer -> exit {rc}, reason: {err!r}"); bad += not (rc == 2 and err)
rc, out, err = run("probe", T / "missing.mp4")
print(f"missing file -> exit {rc}, reason: {err!r}"); bad += not (rc == 2 and err)
sys.exit(1 if bad else 0)
