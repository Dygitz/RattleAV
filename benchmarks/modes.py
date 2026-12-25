"""Compare exact and bounded directional intra search, without copying the photos."""
import csv
from hashlib import sha256
from importlib.util import find_spec
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile

from encoder import ENC, MEASURE, quality
from directional import reference, stripes
from frames import corpus
from check import decode

IMAGES = {
    "china": "8378025ad2519d649d02e32bd98990db4ab572357d9f09841c2fbfbb4fefad29",
    "flower": "a77f6ec41e353afdf8bdff2ea981b2955535d8d83294f8cfa49cf4e423dd5638",
}
MODES = ("pcm", "exact", "directional")
SLOTS = ("y_v", "y_h", "y_dc", "uv_dc", "uv_h", "uv_v", "pcm")
ROUNDS, REPS = 5, 32


def images():
    yield from corpus()
    yield from stripes()
    folder = Path(find_spec("sklearn").origin).parent / "datasets/images"
    for name, digest in IMAGES.items():
        path = folder / (name + ".jpg")
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"wrong photo version for {name}")
        data = subprocess.check_output([
            "ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-i", path,
            "-vf", "crop=128:128:256:148", "-threads", "1", "-pix_fmt", "yuv420p",
            "-f", "rawvideo", "-"], timeout=15)
        yield name, 128, 128, data


def jobs(tmp):
    for name, w, h, data in images():
        raw = tmp / (name + ".yuv")
        raw.write_bytes(data)
        for mode in MODES:
            args = [ENC, raw, str(w), str(h)]
            stream = subprocess.check_output([*args, mode, "1"], timeout=10)
            path = tmp / "idr.h264"
            path.write_bytes(stream)
            pixels = subprocess.check_output([ENC, "--decode", path], timeout=10)
            if pixels != decode(stream):
                raise ValueError((name, mode, "decoder disagreement"))
            scores = quality(data, pixels, w, h)
            cap = 8 if mode == "directional" else 0
            if scores["max_error"] > cap:
                raise ValueError((name, mode, "quality"))
            stats = [[0]*4 for _ in SLOTS]
            stats[-1] = [64, 64, 0, 64]
            if mode != "pcm":
                label = "stats" if cap else "exact-stats"
                r = subprocess.run([*args, label, "1"], check=True, capture_output=True, timeout=10)
                stats = [list(map(int, line.split())) for line in r.stderr.splitlines()]
                if stream != r.stdout or (stream, pixels, stats) != reference(data, w, h, cap):
                    raise ValueError((name, mode, "search"))
            fields = dict(image=name, mode=mode, size=len(stream), **scores,
                          input_sha256=sha256(data).hexdigest(), sha256=sha256(stream).hexdigest())
            for label, costs in zip(SLOTS, stats):
                for key, value in zip(("tried", "viable", "sse", "chosen"), costs):
                    fields[f"{label}_{key}"] = value
            yield [*args, mode], stream, fields


def measure(tmp):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    cases = list(jobs(tmp))
    results = []
    for i in range(ROUNDS):
        for cmd, stream, fields in (cases if i%2 == 0 else reversed(cases)):
            r = subprocess.run([MEASURE, "--cpu", *cmd, str(REPS)], capture_output=True,
                               check=True, timeout=60)
            wall, rss, us = map(int, r.stderr.split())
            if r.stdout != stream or min(wall, rss, us) <= 0:
                raise ValueError((fields["image"], fields["mode"], i))
            results.append(dict(**fields, trial=i+1, cpu=cpu, repetitions=REPS,
                                cpu_us=us, rss_kib=rss, wall_ns=wall))
    return results


def summarize(rows):
    for name in dict.fromkeys(r["image"] for r in rows):
        for mode in MODES:
            group = [r for r in rows if r["image"] == name and r["mode"] == mode]
            if len(group) != ROUNDS or len({r["sha256"] for r in group}) != 1:
                raise ValueError((name, mode))
            cpu = median(int(r["cpu_us"])/int(r["repetitions"]) for r in group)
            peak = max(int(r["rss_kib"]) for r in group)
            r = group[0]
            print(name, mode, r["size"], r["pcm_chosen"], r["max_error"], r["y_psnr_db"],
                  f"{cpu:.1f}", peak, file=sys.stderr)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with tempfile.TemporaryDirectory() as folder:
            rows = measure(Path(folder))
        writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    else:
        with open(sys.argv[1], newline="") as f:
            rows = list(csv.DictReader(f))
    summarize(rows)
