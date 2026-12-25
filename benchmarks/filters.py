"""Compare two complete decode → crop → halve → RGB paths on one CPU."""
import csv
from hashlib import sha256
import json
from math import log10
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
COUNT, TRIALS = 30, 5
W, H = 640, 360
X, Y, CW, CH = 10, 6, 620, 348
DW, DH = CW//2, CH//2
FRAME = 3*DW*DH


def reference(clip):
    """Box means as exact quarter codes, rounded only after the RGB matrix."""
    data = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-i", clip,
        "-threads", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"], timeout=60)
    n = W*H
    if len(data) != COUNT*n*3//2:
        raise ValueError("unexpected decode length")
    out = bytearray()
    for k in range(COUNT):
        planes = []
        for offset, step in [(0, 1), (n, 2), (5*n//4, 2)]:
            start = k*n*3//2 + offset
            stride = W//step
            plane = []
            for row in range(Y//step, (Y+CH)//step, 2):
                a = start + row*stride + X//step
                for p in range(a, a+CW//step, 2):
                    plane.append((data[p]+data[p+1]+data[p+stride]+data[p+stride+1])/4)
            planes.append(plane)
        luma, cb, cr = planes
        for i, v in enumerate(luma):
            j = (i//DW//2)*(DW//2) + (i%DW)//2
            level = (v-16)/219
            r = level + 1.5748*(cr[j]-128)/224
            b = level + 1.8556*(cb[j]-128)/224
            g = (level - 0.2126*r - 0.0722*b)/0.7152
            out.extend(max(0, min(255, int(c*255 + 0.5))) for c in (r, g, b))
    return out


def measure(directory):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    clip = directory / "input.mp4"
    output = directory / "output.rgb"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
        f"testsrc2=s={W}x{H}:r=25", "-frames:v", str(COUNT), "-c:v", "libx264",
        "-profile:v", "baseline", "-threads:v", "1", "-crf", "23", "-g", "15",
        "-sc_threshold", "0", "-refs", "1", "-bf", "0", "-x264-params", "slices=2",
        "-video_track_timescale", "90000", clip], check=True, timeout=60)
    ref = reference(clip)
    digest = None
    rows = []
    for trial in range(TRIALS+1):
        for mode in (("scalar", "auto") if trial % 2 else ("auto", "scalar")):
            args = ["-scalar"] if mode == "scalar" else []
            p = subprocess.run([
                ROOT / "build/measure", "--cpu", ROOT / "build/rattleav", "-i", clip,
                "-map", "0:0", "-c", "rawvideo", "-crop", f"{X}:{Y}:{CW}:{CH}",
                "-scale", f"{DW}:{DH}", "-rgb", "bt709:limited:center", *args, output],
                check=True, capture_output=True, timeout=120)
            wall, rss, micros = map(int, p.stderr.split())
            pixels = output.read_bytes()
            output.unlink()
            report = [json.loads(line) for line in p.stdout.splitlines()]
            if min(wall, rss, micros) <= 0 or len(report) != COUNT or len(pixels) != len(ref):
                raise ValueError("invalid timing or output length")
            for i, r in enumerate(report):
                if (r["frame"], r["pts"], r["dts"], r["duration"], r["timescale"],
                    r["width"], r["height"], r["offset"], r["bytes"], r["pix_fmt"]) != (
                        i, i*3600, i*3600, 3600, 90000, DW, DH, i*FRAME, FRAME, "rgb24"):
                    raise ValueError(r)
            actual = sha256(pixels).hexdigest()
            if digest is None:
                digest = actual
                peak = max(abs(a-b) for a, b in zip(pixels, ref))
                sse = sum((a-b)**2 for a, b in zip(pixels, ref))
            if digest != actual:
                raise ValueError("output differs between trials or paths")
            if trial:
                rows.append(dict(mode=mode, trial=trial, cpu=cpu, frames=COUNT, wall_ns=wall,
                                 cpu_us=micros, rss_kib=rss, max_error=peak, sse=sse, sha256=digest))
    return rows


def summarize(rows):
    if len(rows) != 2*TRIALS or len({(r["sha256"], r["sse"], r["max_error"]) for r in rows}) != 1:
        raise ValueError("inconsistent output")
    for mode in ("auto", "scalar"):
        group = [r for r in rows if r["mode"] == mode]
        if sorted(int(r["trial"]) for r in group) != list(range(1, TRIALS+1)):
            raise ValueError(mode)
        fps = median(COUNT*1e9/int(r["wall_ns"]) for r in group)
        ms = median(int(r["cpu_us"])/1000 for r in group)
        rss = max(int(r["rss_kib"]) for r in group)
        print(f"{mode}: {fps:.2f} fps, {ms:.3f} CPU ms, {rss} KiB", file=sys.stderr)
    sse = int(rows[0]["sse"])
    psnr = 10*log10(255**2*COUNT*FRAME/sse) if sse else float("inf")
    print(f"Max error {rows[0]['max_error']}, RGB PSNR {psnr:.2f} dB", file=sys.stderr)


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
