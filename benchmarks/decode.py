"""Measure verified MP4 to YUV output, including timing records and publication."""
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SIZES = ("640x360", "1280x720", "1920x1080")
COUNT = 30
ROUNDS = 5


def measure(folder):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    if os.sched_getaffinity(0) != {cpu}:
        raise RuntimeError("CPU affinity unavailable")
    clip = folder / "source.mp4"
    output = folder / "decoded.yuv"
    rows = []
    for size in SIZES:
        w, h = map(int, size.split("x"))
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
            f"testsrc2=s={size}:r=25", "-frames:v", str(COUNT), "-c:v", "libx264",
            "-profile:v", "baseline", "-threads:v", "1", "-crf", "23", "-g", "15",
            "-sc_threshold", "0", "-refs", "1", "-bf", "0", "-x264-params", "slices=2",
            clip], check=True, timeout=60)
        ref = subprocess.check_output([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-i", clip,
            "-threads", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], timeout=90)
        if len(ref) != COUNT*w*h*3//2:
            raise ValueError(size)
        digest = sha256(ref).hexdigest()
        del ref
        for trial in range(ROUNDS+1):
            p = subprocess.run([
                ROOT / "build/measure", ROOT / "build/rattleav", "-i", clip,
                "-map", "0:0", "-c", "rawvideo", output],
                capture_output=True, check=True, timeout=120)
            wall, peak = map(int, p.stderr.split())
            report = [json.loads(line) for line in p.stdout.splitlines()]
            if (wall <= 0 or peak <= 0 or len(report) != COUNT or
                    sha256(output.read_bytes()).hexdigest() != digest):
                raise ValueError((size, trial))
            output.unlink()
            if trial:
                rows.append(dict(size=size, frames=COUNT, trial=trial, cpu=cpu,
                                 wall_ns=wall, rss_kib=peak, sha256=digest))
    return rows


def summarize(rows):
    for size in SIZES:
        group = [r for r in rows if r["size"] == size]
        if len(group) != ROUNDS or len({r["sha256"] for r in group}) != 1:
            raise ValueError(size)
        fps = median(int(r["frames"]) * 1e9 / int(r["wall_ns"]) for r in group)
        peak = max(int(r["rss_kib"]) for r in group)
        print(size, f"{fps:.2f} fps", f"{peak} KiB", file=sys.stderr)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with tempfile.TemporaryDirectory() as folder:
            results = measure(Path(folder))
        writer = csv.DictWriter(sys.stdout, fieldnames=results[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    else:
        with open(sys.argv[1], newline="") as f:
            results = list(csv.DictReader(f))
    summarize(results)
