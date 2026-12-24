"""Check exact ticks and display strings via synthetic movies or generated fixtures."""

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from movie_cases import box, movie, track


def edits(*entries, version=0, rate=0x10000, flags=0, count=None, tail=b""):
    count = len(entries) if count is None else count
    body = struct.pack(">II", (version << 24) | flags, count)
    for ticks, start in entries:
        body += struct.pack(">QqI" if version else ">IiI", ticks, start, rate)
    return box(b"edts", box(b"elst", body + tail))


def run(exe, path):
    return subprocess.run([exe, path], capture_output=True, text=True, timeout=10)


def synthetic(exe, folder):
    unknown = 2**32 - 1
    wide = 2**64 - 1
    count = 0

    def check(name, data, *lines, error=None):
        nonlocal count
        path = folder / name
        path.write_bytes(data)
        result = run(exe, path)
        expected = list(lines) + ([error] if error else [])
        if result.returncode != int(error is not None) or result.stdout.splitlines() != expected:
            raise AssertionError(f"{name}: expected {expected}, got {result}")
        count += 1

    second = "1/1000 1000 1.000000"
    audio = track(7, b"soun", scale=44100, duration=44101, track_duration=111)
    video = track(5, duration=1, track_duration=222)
    check("unequal", movie(audio, video), second,
          "1/44100 44101 1.000023", "1/90000 1 0.000011")
    check("unknown", movie(track(1, duration=unknown), duration=unknown),
          "1/1000 - -", "1/90000 - -")
    check("unknown-wide", movie(track(1, duration=wide, version=1), duration=wide, version=1),
          "1/1000 - -", "1/90000 - -")
    check("zero", movie(track(1, duration=0), duration=0),
          "1/1000 0 0.000000", "1/90000 0 0.000000")
    check("round", movie(track(1, scale=2000000, duration=1999999), scale=2000000, duration=1),
          "1/2000000 1 0.000001", "1/2000000 1999999 1.000000")
    check("priming", movie(track(1, b"soun", edts=edits((1000, 1024)), scale=48000,
                                 duration=49024)), second, "1/48000 48000 1.000000")
    check("empty", movie(track(1, b"soun", edts=edits((250, -1), (5, 80)), scale=44100,
                               duration=unknown)), second, "1/44100 221 0.005011")
    check("empty-wide", movie(track(1, edts=edits((500, -1), (2**33, 2**32), version=1)),
                              duration=2**34, version=1),
          "1/1000 17179869184 17179869.184000", "1/90000 773094113280 8589934.592000")
    check("long", movie(track(1, version=1, scale=1, duration=wide - 1)),
          second, "1/1 18446744073709551614 18446744073709551614.000000")
    check("wide-product", movie(track(1, scale=unknown, edts=edits((wide - 1, 0), version=1)),
                                scale=unknown, duration=0),
          "1/4294967295 0 0.000000", "1/4294967295 18446744073709551614 4294967297.000000")
    check("overflow", movie(track(1, edts=edits((wide - 1, 0), version=1))),
          second, error="Overflow")

    unsupported = {
        "zero-count": edits(),
        "lone-empty": edits((1, -1)),
        "wrong-order": edits((1, 0), (1, -1)),
        "two-media": edits((1, 0), (1, 0)),
        "negative": edits((1, -2)),
        "negative-wide": edits((1, -2), version=1),
        "many": edits((2, -1), (4, 1), (3, 1)),
        "slow": edits((1, 0), rate=0x8000),
        "fractional": edits((1, 0), rate=0x10001),
        "future": edits((1, 0), version=2),
    }
    for name, data in unsupported.items():
        check(name, movie(track(1, edts=data)), second, error="UnsupportedEdit")

    one = edits((1, 0))
    malformed = {
        "flags": edits((1, 0), flags=1),
        "missing": box(b"edts"),
        "duplicate-list": box(b"edts", one[8:] * 2),
        "duplicate-edts": one * 2,
        "short-header": box(b"edts", box(b"elst", bytes(7))),
        "short-entry": edits(count=1, tail=bytes(11)),
        "short-wide": edits(count=1, version=1, tail=bytes(19)),
        "count": edits((1, 0), count=unknown),
        "extra": edits((1, 0), tail=b"X"),
    }
    for name, data in malformed.items():
        check(name, movie(track(1, edts=data)), second, error="InvalidEdit")
    print(f"{count} timing cases passed.")


def fixtures(exe, folder):
    expected = Path(__file__).resolve().parents[2] / "fixtures" / "expected.json"
    cases = json.loads(expected.read_text())["cases"]
    for name, case in cases.items():
        if case["exit"] != 0:
            continue
        output = case["stdout"]
        result = run(exe, folder / name)
        lines = result.stdout.splitlines()
        streams = [f"{s['time_base']} {s['duration_ts']} {s['duration']}" for s in output["streams"]]
        if (result.returncode or not lines or lines[0].split()[-1] != output["format"]["duration"]
                or lines[1:] != streams):
            raise AssertionError(f"{name}: expected {output}, got {result}")
    print("Generated movie and stream times match the fixture snapshots.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as temp:
        synthetic(binary, Path(temp))
    if len(sys.argv) > 2:
        fixtures(binary, Path(sys.argv[2]))
