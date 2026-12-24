"""Measure fresh CLI processes on four warm MP4s. Run from the repository root."""
import csv
import hashlib
import math
import platform
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fixtures"))
from compare import ENTRIES, MEDIA, differences, parse, run

BIN = ROOT / "build"
TOOLS = ("rattleprobe", "ffprobe")
CASES = ("startup", "pair-front.mp4", "pair-end.mp4", "large-front.mp4", "large-end.mp4")
WARMUPS, ROUNDS = 3, 50


def commands(name):
    if name == "startup":
        return ([BIN / "rattleprobe", "--help"], ["ffprobe", "-version"])
    return ([BIN / "rattleprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", name],
            ["ffprobe", "-v", "error", "-show_entries", ENTRIES, "-of", "json", name])


def metadata(raw, tool):
    data = parse(raw)
    if tool == "ffprobe":
        data = {key: data[key] for key in ("format", "streams")}
    return data


def check(name, raw, tool, expected):
    if name == "startup":
        if not raw.startswith(b"Usage: rattleprobe" if tool == "rattleprobe" else b"ffprobe version"):
            raise ValueError(f"{tool} startup failed")
        return
    for error in differences(expected, metadata(raw, tool)):
        raise ValueError(f"{name} {tool} {error}")


def inspect(name):
    path = MEDIA / name
    size = path.stat().st_size
    offsets = {}
    with path.open("rb") as f:
        while f.tell() < size:
            start = f.tell()
            header = f.read(8)
            width = int.from_bytes(header[:4], "big")
            if width < 8 or start + width > size:
                raise ValueError(f"{name} invalid box at {start}")
            offsets[header[4:]] = start
            f.seek(start + width)
    if (offsets[b"moov"] < offsets[b"mdat"]) != ("front" in name):
        raise ValueError(f"{name} unexpected layout")
    if (size >= 100_000_000) != name.startswith("large"):
        raise ValueError(f"{name} unexpected size")
    # A sequential pass warms each file and records exactly which bytes were used.
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    ref = commands(name)[1]
    ref[2] = "debug"
    ff = run(ref)
    ff.check_returncode()
    data = metadata(ff.stdout, "ffprobe")
    if [s["codec_name"] for s in data["streams"]] != ["h264", "aac"]:
        raise ValueError(f"{name} expected H.264 then AAC")
    reads, = re.findall(rb"Statistics: (\d+) bytes read", ff.stderr)
    counter = run([BIN / "count-reads", name])
    counter.check_returncode()
    check(name, counter.stdout, "rattleprobe", data)
    print(name, size, digest.hexdigest(), "bytes read (rattleprobe, ffprobe)",
          int(counter.stderr), int(reads), file=sys.stderr)
    return data


def summary(rows):
    for name in CASES:
        for tool in TOOLS:
            subset = [r for r in rows if r["input"] == name and r["tool"] == tool]
            times = sorted(int(r["wall_ns"]) / 1e6 for r in subset)
            if len(times) != ROUNDS:
                raise ValueError("incomplete samples")
            peak = max(int(r["rss_kib"]) for r in subset)
            print(name, tool, f"{statistics.median(times):.3f}",
                  f"{times[math.ceil(0.95 * len(times)) - 1]:.3f}", peak, file=sys.stderr)


def main():
    print(platform.system(), platform.release(), platform.machine(), platform.python_version(),
          file=sys.stderr)
    expected = {name: inspect(name) for name in CASES[1:]}
    rows = []
    for n in range(-WARMUPS, ROUNDS):
        for offset in range(len(CASES)):
            name = CASES[(n + offset) % len(CASES)]
            pair = commands(name)
            for idx in (n % 2, 1 - n % 2):
                child = run([BIN / "measure", *pair[idx]])
                child.check_returncode()
                ns, rss = map(int, child.stderr.split())
                check(name, child.stdout, TOOLS[idx], expected.get(name))
                if n >= 0:
                    rows.append(dict(round=n + 1, input=name, tool=TOOLS[idx],
                                     wall_ns=ns, rss_kib=rss))
    summary(rows)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with open(sys.argv[1], newline="") as f:
            summary(list(csv.DictReader(f)))
    else:
        main()
