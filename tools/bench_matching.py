"""Time feature matching of the COLMAP programs in a package on drawn pictures (no photos needed).

    python tools/bench_matching.py <folder with colmap programs> <work folder> [<pictures> [<threads or NAME=VALUE ...>]]

An argument NAME=VALUE (several joined with +) adds a run with those environment variables set, e.g. OMP_NUM_THREADS=1.
An argument --Option=value (several joined with +) adds a run with those options of the matcher.

Draws pictures of one textured plane seen from shifted positions, extracts features once with the first program, then runs
exhaustive matching with every program found (colmap, colmap-avx2) and prints the seconds and the number of verified pairs.
"""
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image


def draw(folder: Path, count: int):
    rng = np.random.default_rng(7)
    big = np.zeros((2600, 3400), np.float32)
    for cell in (4, 8, 16, 32, 64):                      # texture with detail at several scales
        small = rng.random((2600 // cell + 2, 3400 // cell + 2)).astype(np.float32)
        layer = np.asarray(Image.fromarray(small).resize((3400, 2600), Image.BICUBIC))
        big += layer * cell ** 0.5
    big = (255 * (big - big.min()) / (big.max() - big.min())).astype(np.uint8)
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        x, y = 60 + 45 * (i % 8), 40 + 60 * (i // 8)
        Image.fromarray(big[y:y + 1500, x:x + 2000]).convert("RGB").save(folder / f"p{i:03d}.jpg", quality=92)


def run(cmd, env):
    """Run a program; returns (exit code, end of its error output, seconds, user CPU seconds, kernel CPU seconds)."""
    t = time.time()
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
        err = p.communicate()[1]
        ft = [wintypes.FILETIME() for _ in range(4)]
        ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(p._handle)), *[ctypes.byref(f) for f in ft])
        kernel, user = [((f.dwHighDateTime << 32) | f.dwLowDateTime) / 1e7 for f in ft[2:]]
        return p.returncode, err, time.time() - t, user, kernel
    import resource
    a = resource.getrusage(resource.RUSAGE_CHILDREN)
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
    b = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.returncode, r.stderr, time.time() - t, b.ru_utime - a.ru_utime, b.ru_stime - a.ru_stime


def main():
    programs = sorted(Path(sys.argv[1]).glob("colmap*.exe")) or sorted(p for p in Path(sys.argv[1]).glob("colmap*") if p.is_file())
    work = Path(sys.argv[2])
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 24
    threads = [int(x) for x in sys.argv[4:] if "=" not in x] or [-1]
    envs = [{}] + [dict(kv.split("=", 1) for kv in x.split("+")) for x in sys.argv[4:] if "=" in x]   # a key that starts with -- is an option
    shutil.rmtree(work, ignore_errors=True)
    draw(work / "images", count)
    db = work / "features.db"
    t = time.time()
    subprocess.check_call([str(programs[0]), "feature_extractor", "--database_path", str(db), "--image_path", str(work / "images"),
                           "--FeatureExtraction.use_gpu", "0"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    con = sqlite3.connect(db)
    n = con.execute("select avg(rows) from keypoints").fetchone()[0]
    con.close()
    print(f"pictures {count}, features per picture {n:.0f}, extraction {time.time() - t:.1f} s")
    for prog in programs:
        for th in threads:
            for env in envs if th == threads[0] else [{}]:
                extra = [v for k, val in env.items() if k.startswith("--") for v in (k, val)]
                d = work / "run.db"
                shutil.copy(db, d)
                code, err, dt, user, kernel = run([str(prog), "exhaustive_matcher", "--database_path", str(d), "--FeatureMatching.use_gpu", "0",
                                                   "--FeatureMatching.num_threads", str(th), *extra], {**os.environ, **{k: v for k, v in env.items() if not k.startswith("--")}})
                if code:
                    print(f"{prog.name} threads {th} {env or ''}: failed ({code}) {err.decode(errors='replace')[-200:]}")
                    continue
                con = sqlite3.connect(d)
                pairs, inl = con.execute("select count(*), sum(rows) from two_view_geometries where rows > 0").fetchone()
                raw = con.execute("select count(*), sum(rows) from matches where rows > 0").fetchone()
                con.close()
                print(f"{prog.name} threads {th} {env or ''}: {dt:.1f} s (CPU user {user:.1f} s, kernel {kernel:.1f} s), verified pairs {pairs}, inlier matches {inl}, matched pairs {raw[0]}, matches {raw[1]}")


if __name__ == "__main__":
    main()
