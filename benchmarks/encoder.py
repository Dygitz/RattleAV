"""Measure complete intra pictures. Write a CSV to stdout after verifying every output."""
import csv
import hashlib
import math
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests/encoder"))
from frames import corpus

ENC = ROOT / "build/encoder"
MEASURE = ROOT / "build/measure"
FPS = 25
ROUNDS = 7
REPS = 512


def quality(original, decoded, width, height):
    if len(decoded) != len(original) or len(original) != width * height * 3 // 2:
        raise ValueError("wrong frame length")
    diff = [a - b for a, b in zip(original, decoded)]
    n = width * height
    scores = {}
    for component, errors in [("y", diff[:n]), ("cb", diff[n:n+n//4]), ("cr", diff[n+n//4:])]:
        sse = sum(d*d for d in errors)
        scores[component + "_psnr_db"] = ("exact" if not sse else
            f"{10 * math.log10(255**2 * len(errors) / sse):.3f}")
    return dict(max_error=max(map(abs, diff)), **scores)


def prepare(root):
    jobs = []
    for name, width, height, data in corpus():
        raw = root / (name + ".yuv")
        raw.write_bytes(data)
        for mode in ("pcm", "adaptive"):
            command = [ENC, raw, str(width), str(height), mode]
            stream = subprocess.check_output([*command, "1"], timeout=10)
            path = root / f"{name}-{mode}.h264"
            path.write_bytes(stream)
            pixels = subprocess.check_output([ENC, "--decode", path], timeout=10)
            ffmpeg = subprocess.check_output([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
                "-c:v", "h264", "-f", "h264", "-i", path, "-frames:v", "1", "-threads", "1",
                "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"
            ], timeout=15)
            if pixels != ffmpeg:
                raise ValueError(f"decoder mismatch on {name} {mode}")
            scores = quality(data, pixels, width, height)
            if scores["max_error"] > (0 if mode == "pcm" else 8):
                raise ValueError(f"error bound exceeded on {name} {mode}")
            fields = dict(frame=name, mode=mode, bytes=len(stream), bps_25fps=len(stream)*8*FPS,
                          sha256=hashlib.sha256(stream).hexdigest(), **scores)
            jobs.append((command, stream, fields))
    return jobs


def measure(root):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    if os.sched_getaffinity(0) != {cpu}:
        raise RuntimeError("CPU affinity unavailable")
    jobs = prepare(root)
    rows = []
    for i in range(ROUNDS):
        for command, stream, fields in (jobs if i % 2 == 0 else reversed(jobs)):
            p = subprocess.run([MEASURE, "--cpu", *command, str(REPS)],
                               capture_output=True, check=True, timeout=60)
            wall, peak, cpu_us = map(int, p.stderr.split())
            if p.stdout != stream or min(wall, peak, cpu_us) <= 0:
                raise ValueError(f"invalid sample for {fields['frame']} {fields['mode']}")
            rows.append(dict(**fields, trial=i+1, cpu=cpu, repetitions=REPS,
                             cpu_us=cpu_us, wall_ns=wall, rss_kib=peak))
    return rows


def summarize(rows):
    for name, _, _, _ in corpus():
        for mode in ("pcm", "adaptive"):
            group = [r for r in rows if r["frame"] == name and r["mode"] == mode]
            if len(group) != ROUNDS or len({r["sha256"] for r in group}) != 1:
                raise ValueError(f"inconsistent results for {name} {mode}")
            cpu = median(int(r["cpu_us"])/int(r["repetitions"]) for r in group)
            rss = max(int(r["rss_kib"]) for r in group)
            r = group[0]
            print(name, mode, r["bytes"], r["bps_25fps"], r["max_error"],
                  r["y_psnr_db"], r["cb_psnr_db"], r["cr_psnr_db"],
                  f"{cpu:.2f} us/frame", f"{rss} KiB", file=sys.stderr)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with tempfile.TemporaryDirectory() as tmp:
            samples = measure(Path(tmp))
        summarize(samples)
        out = csv.DictWriter(sys.stdout, fieldnames=samples[0].keys(), lineterminator="\n")
        out.writeheader()
        out.writerows(samples)
    elif len(sys.argv) == 2:
        with open(sys.argv[1], newline="") as f:
            summarize(list(csv.DictReader(f)))
    else:
        raise SystemExit("usage: python3 -B benchmarks/encoder.py [results.csv]")
