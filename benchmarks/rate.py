"""Validate the paced stream before timing identical encoder-only runs."""
import csv
from hashlib import sha256
from math import log10
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from photos import crops

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tests"))
from timed.check import verify
from timed.pacing import exercise

TRIALS = 3
RATES = (400000, 800000, 1200000)


def pan(data, i):
    result = bytearray()
    for base, width in [(0, 128), (16384, 64), (20480, 64)]:
        x = i*(width//64) % width
        for y in range(width):
            a = base+y*width
            result.extend(data[a+x:a+width])
            result.extend(data[a:a+x])
    return bytes(result)


def quality(source, recon):
    result = {}
    for tag, a, b in (("y", 0, 16384), ("cb", 16384, 20480), ("cr", 20480, 24576)):
        sse = sum((x-y)**2 for frame, out in zip(source, recon)
                  for x, y in zip(frame[a:b], out[a:b]))
        psnr = 10*log10(255**2*len(source)*(b-a)/sse) if sse else float("inf")
        result[tag+"_psnr_db"] = f"{psnr:.3f}"
    return result


def cases(exe, folder):
    images = [f for _, _, _, f in crops()]
    for label, period in [("pan", 50), ("cuts", 5), ("noise", 0)]:
        if period:
            frames = [pan(images[(i//period)%2], i) for i in range(50)]
        else:
            # Replace the top quarter of each plane independently on every frame.
            rng = Random(83)
            frames = [b"".join(rng.randbytes(n//4) + bytes([128])*(3*n//4)
                                for n in (16384, 4096, 4096)) for _ in range(50)]
        for rate in RATES:
            path = folder/(label+".yuv")
            result, qps, fills, cmd = exercise(exe, path, 128, 128, frames, rate, [3600]*50, 25)
            starts = verify(exe, folder/"wrapped.mp4", result, True)
            assert starts == 2
            packets, recon, _ = result
            stream = b"".join(packets)
            data = dict(clip=label, target_bps=rate, bps=4*len(stream),
                        nonfiller_bps=4*(len(stream)-sum(fills)), filler_bytes=sum(fills),
                        min_qp=min(qps), max_qp=max(qps), max_packet=max(map(len, packets)),
                        **quality(frames, recon), input_sha256=sha256(path.read_bytes()).hexdigest(),
                        sha256=sha256(stream).hexdigest())
            yield cmd, stream, data


def measure(exe, launcher, folder):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    jobs = list(cases(exe, folder))
    rows = []
    for i in range(TRIALS):
        for cmd, expected, data in (jobs if i%2 == 0 else reversed(jobs)):
            got = subprocess.run([launcher, "--cpu", *cmd], check=True, capture_output=True,
                                 timeout=120)
            assert got.stdout == expected
            ns, rss, us = map(int, got.stderr.split())
            assert min(ns, rss, us) > 0
            rows.append(dict(**data, trial=i+1, cpu=cpu, wall_ns=ns, rss_kib=rss, cpu_us=us))
    return rows


def summarize(rows):
    for label in ("pan", "cuts", "noise"):
        for rate in RATES:
            group = [r for r in rows if r["clip"] == label and int(r["target_bps"]) == rate]
            assert len(group) == TRIALS and len({r["sha256"] for r in group}) == 1
            r = group[0]
            fps = median(50e9/int(t["wall_ns"]) for t in group)
            peak = max(int(t["rss_kib"]) for t in group)
            cpu = median(int(t["cpu_us"])/50000 for t in group)
            print(label, rate, r["bps"], r["nonfiller_bps"], r["y_psnr_db"], r["cb_psnr_db"],
                  r["cr_psnr_db"], f"{fps:.2f}", f"{cpu:.2f}", peak, file=sys.stderr)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with open(sys.argv[1], newline="") as f:
            rows = list(csv.DictReader(f))
    else:
        with TemporaryDirectory() as tmp:
            rows = measure(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))
        writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    summarize(rows)
