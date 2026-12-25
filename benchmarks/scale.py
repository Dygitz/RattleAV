"""Time paired in-memory 2x downscales, pinned to one available Linux CPU."""
import csv
import hashlib
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
import tempfile


WARMUP = 6
ROUNDS = 40
SIZES = [(640, 480, 640), (1920, 1080, 1920), (1921, 1081, 1984), (3840, 2160, 3840)]


def summarize(records):
    for width, height, stride in SIZES:
        group = [r for r in records if int(r["width"]) == width]
        if len(group) != ROUNDS or len({r["output_sha256"] for r in group}) != 1:
            raise ValueError(f"inconsistent data for width {width}")
        rates = []
        for field in ("scalar_ns", "simd_ns"):
            values = sorted(int(r[field]) for r in group)
            ns = median(values)
            rate = width * height * 1000 / ns
            rates.append(rate)
            print(f"{width}x{height} stride {stride} {field} median {ns:g} "
                  f"p95 {values[37]}  {rate:.2f} input MP/s", file=sys.stderr)
        print(f"SIMD/scalar {rates[1] / rates[0]:.2f}x", file=sys.stderr)


def measure(binary, path):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    if os.sched_getaffinity(0) != {cpu}:
        raise RuntimeError("CPU affinity unavailable")
    print(f"CPU {cpu}, executable SHA-256 {hashlib.sha256(binary.read_bytes()).hexdigest()}",
          file=sys.stderr)
    for width, height, stride in SIZES:
        path.write_bytes(random.Random(width).randbytes(stride * height))
        proc = subprocess.run([binary, path, str(width), str(height), str(stride),
                               str(WARMUP + ROUNDS)], capture_output=True, check=True, timeout=120)
        pairs = proc.stderr.splitlines()
        expected = ((width + 1) // 2) * ((height + 1) // 2)
        if len(pairs) != WARMUP + ROUNDS or len(proc.stdout) != expected:
            raise ValueError("wrong number of timings or output bytes")
        digest = hashlib.sha256(proc.stdout).hexdigest()
        for index, pair in enumerate(pairs[WARMUP:]):
            scalar, simd = map(int, pair.split())
            yield dict(width=width, height=height, stride=stride, pair=index,
                       scalar_ns=scalar, simd_ns=simd, output_sha256=digest)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        with open(sys.argv[1], newline="") as src:
            summarize(list(csv.DictReader(src)))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            records = list(measure(Path("build/scale"), Path(tmp) / "plane"))
        summarize(records)
        writer = csv.DictWriter(sys.stdout, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
