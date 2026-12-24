"""Probe synthetic esds records and optionally compare real AAC tracks with ffprobe."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from movie_cases import box, movie
from sample_cases import audio, entry


RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000,
         22050, 16000, 12000, 11025, 8000, 7350)
NO_SBR = bytes.fromhex("56 e5 00")
FULL_BOX = bytes(4)
ES_HEADER = bytes.fromhex("00 01 00")
DECODER_HEADER = b"\x40\x15" + bytes(11)


def asc(index=4, channels=1, *, rate=None, profile=2, flags=0):
    bits = f"{profile:05b}{index:04b}"
    if rate is not None:
        bits += f"{rate:024b}"
    bits += f"{channels:04b}{flags:03b}"
    return int(bits, 2).to_bytes(len(bits) // 8, "big")


def desc(tag, data, width=1):
    groups = [(len(data) >> i) & 127 for i in range(0, width * 7, 7)]
    return bytes([tag] + [128 + n for n in reversed(groups[1:])] + [groups[0]]) + data


def record(data, width=1, *, header=ES_HEADER, decoder=DECODER_HEADER, extra=b"", sl=b""):
    specific = desc(5, data, width)
    config = desc(4, decoder + specific + extra, width)
    return FULL_BOX + desc(3, header + config + sl, width)


def check(exe, path, expected, code=0):
    result = subprocess.run([exe, path], capture_output=True, text=True, timeout=10)
    if result.returncode != code or result.stdout.splitlines() != expected:
        raise AssertionError(f"{path.name}: expected {code}, {expected}, got {result}")


def synthetic(exe, folder):
    count = 0

    def probe(name, body, expected, code=0):
        nonlocal count
        path = folder / name
        # A following sibling must never supply bytes to a short esds.
        children = box(b"esds", body) + box(b"free", record(asc()))
        path.write_bytes(movie(audio(entry(b"mp4a", children))))
        check(exe, path, [expected], code)
        count += 1

    for index, rate in enumerate(RATES):
        channels = 1 + index % 2
        probe(f"indexed-{rate}", record(asc(index, channels), width=1 + index % 4),
              f"LC {rate} {channels}")
    for rate in (1, 12345, 44100, 0xffffff):
        probe(f"explicit-{rate}", record(asc(15, 2, rate=rate) + NO_SBR), f"LC {rate} 2")
    probe("ffmpeg", record(asc(3, 2) + NO_SBR, width=4, sl=desc(6, b"\x02", 4)), "LC 48000 2")
    probe("ocr", record(asc(flags=4), header=bytes.fromhex("00 01 3f 00 01")), "LC 44100 1")

    short = DECODER_HEADER + desc(5, asc())[:-1]
    malformed = {
        "short-fullbox": bytes(3),
        "short-tag": FULL_BOX + b"\x03",
        "unterminated": FULL_BOX + b"\x03" + b"\x80" * 4 + bytes(1),
        "huge-size": FULL_BOX + b"\x03\xff\xff\xff\x7f",
        "high-group": FULL_BOX + b"\x03\x81" + record(asc())[5:],
        "truncated-es": record(asc())[:-1],
        "es-spill": record(asc()) + b"x",
        "short-flags": FULL_BOX + desc(3, bytes(2)),
        "short-decoder": FULL_BOX + desc(3, ES_HEADER + desc(4, bytes(12))),
        "missing-asc": FULL_BOX + desc(3, ES_HEADER + desc(4, DECODER_HEADER)),
        "asc-spill": FULL_BOX + desc(3, ES_HEADER + desc(4, short) + desc(6, b"\x02")),
        "overlong-sl": record(asc(), sl=b"\x06\x02\x02"),
        "short-asc": record(asc()[:1]),
        "short-explicit": record(asc(15, rate=44100)[:-1]),
        "explicit-zero": record(asc(15, rate=0)),
        "reserved-13": record(asc(13)),
        "reserved-14": record(asc(14)),
        "reserved-profile": record(asc(profile=0)),
    }
    unsupported = {
        "url": record(asc(), header=bytes.fromhex("00 01 40 00")),
        "dependent": record(asc(), header=bytes.fromhex("00 01 80 00 02")),
        "other-codec": record(asc(), decoder=b"\x6b" + DECODER_HEADER[1:]),
        "non-audio": record(asc(), decoder=b"\x40\x11" + bytes(11)),
        "main": record(asc(profile=1)),
        "he-aac": record(asc(profile=5)),
        "he-aac-v2": record(asc(profile=29)),
        "implicit-sbr": record(asc() + bytes.fromhex("56 e5 80")),
        "pce": record(asc(channels=0)),
        "surround": record(asc(channels=6)),
        "extension": record(asc(flags=1)),
        "core-coder": record(asc(flags=2)),
        "long-asc": record(asc() + bytes(7)),
        "duplicate-asc": record(asc(), extra=desc(5, asc())),
        "other-sl": record(asc(), sl=desc(6, b"\x01")),
    }
    for category, cases in (("Malformed", malformed), ("Unsupported", unsupported)):
        for name, body in cases.items():
            probe(name, body, category, 1)
    print(f"{count} AAC cases passed.")


def compare(exe, path):
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
        "stream=codec_name,profile,sample_rate,channels", "-of", "json", path,
    ], timeout=15)
    tracks = json.loads(raw)["streams"]
    if not tracks or any(t["codec_name"] != "aac" or t["profile"] != "LC" for t in tracks):
        raise AssertionError(f"{path}: expected AAC-LC audio, got {tracks}")
    check(exe, path, [f"{t['profile']} {t['sample_rate']} {t['channels']}" for t in tracks])


def ffmpeg(exe, temp, fixtures):
    for layout, rate in (("mono", 44100), ("stereo", 48000)):
        path = temp / f"{layout}.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            f"anullsrc=r={rate}:cl={layout}", "-t", "1", "-c:a", "aac",
            "-profile:a", "aac_low", path,
        ], check=True, timeout=20)
        compare(exe, path)
    for stem in ("audio-front", "audio-end", "audio-first", "pair-front", "pair-end"):
        compare(exe, fixtures / f"{stem}.mp4")
    print("Mono, stereo and five repository fixtures match ffprobe.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder:
        synthetic(binary, Path(folder))
        if len(sys.argv) > 2:
            ffmpeg(binary, Path(folder), Path(sys.argv[2]).resolve())
