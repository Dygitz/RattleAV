"""Check sample entry framing and payload boundaries, independently of codec syntax."""

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from movie_cases import box, movie, track


def extended(kind, body):
    return struct.pack(">I4sQ", 1, kind, 16 + len(body)) + body


def table(kind, items, count=1, full=0):
    return box(kind, struct.pack(">II", full, count) + items)


def entry(tag, children, *, ref=1, version=0, wrap=box):
    fixed = bytes(6) + struct.pack(">HH", ref, version)
    width = 28 if tag == b"mp4a" else 78
    return wrap(tag, fixed.ljust(width, b"\0") + children)


LOCAL = box(b"url ", bytes.fromhex("00000001"))
VIDEO = b"opaque SPS record"
AUDIO = bytes(4) + b"opaque descriptors"
AVCC = box(b"avcC", VIDEO)
ESDS = box(b"esds", AUDIO)
AVC1 = entry(b"avc1", AVCC)
MP4A = entry(b"mp4a", ESDS)


def media(items, *, count=1, full=0, refs=LOCAL, ref_count=1, extra=b""):
    dref = table(b"dref", refs, ref_count)
    stsd = table(b"stsd", items, count, full)
    return box(b"minf", box(b"dinf", dref) + box(b"stbl", stsd + extra))


def video(items, **opts):
    return track(23, minf=media(items, **opts))


def audio(items):
    return track(7, b"soun", minf=media(items))


def interval(data, tag, payload):
    start = data.index(payload)
    return f"{int.from_bytes(tag, 'big')} {start} {start + len(payload)}"


def check(exe, path, code, output):
    run = subprocess.run([exe, path], capture_output=True, text=True, timeout=10)
    if (run.returncode, run.stdout) != (code, output + "\n"):
        raise AssertionError(f"{path.name}: expected {(code, output)}, got {run}")


def synthetic(exe, folder):
    other = box(b"free", b"ignored")
    wide = entry(b"avc1", other + extended(b"avcC", VIDEO) + other, wrap=extended)
    second = entry(b"avc1", AVCC, ref=2)
    frames = [
        ("video", movie(video(AVC1)), [(b"avc1", VIDEO)]),
        ("audio", movie(audio(MP4A)), [(b"mp4a", AUDIO)]),
        ("wide", movie(audio(MP4A), video(wide)), [(b"mp4a", AUDIO), (b"avc1", VIDEO)]),
        ("second-ref", movie(video(second, refs=LOCAL * 2, ref_count=2)), [(b"avc1", VIDEO)]),
    ]
    for name, data, pairs in frames:
        path = folder / name
        path.write_bytes(data)
        check(exe, path, 0, "\n".join(interval(data, *pair) for pair in pairs))

    unknown = entry(b"zzzz", AVCC)
    bad = [
        ("no-minf", track(1)),
        ("no-stsd", track(1, minf=box(b"minf", box(b"stbl")))),
        ("two-stsd", video(AVC1, extra=table(b"stsd", AVC1))),
        ("zero", video(b"", count=0)),
        ("missing", video(b"")),
        ("one-of-two", video(AVC1, count=2)),
        ("two-of-one", video(AVC1 + unknown)),
        ("huge-count", video(AVC1, count=2**32 - 1)),
        ("short-video", video(box(b"avc1", bytes(77)))),
        ("short-audio", audio(box(b"mp4a", bytes(27)))),
        ("wrong-handler", video(MP4A)),
        ("no-config", video(entry(b"avc1", other))),
        ("wrong-config", audio(entry(b"mp4a", AVCC))),
        ("empty-config", video(entry(b"avc1", box(b"avcC")))),
        ("duplicate-config", audio(entry(b"mp4a", ESDS * 2))),
        ("trailing", video(entry(b"avc1", AVCC + b"x"))),
        ("short-entry-header", video(AVC1[:7])),
        ("entry-spill", video(AVC1[:-1], extra=other)),
        ("config-spill", video(entry(b"avc1", AVCC[:-1]), extra=other)),
        ("short-extended", video(entry(b"avc1", extended(b"avcC", VIDEO)[:15]))),
        ("reference-zero", video(entry(b"avc1", AVCC, ref=0))),
        ("reference-too-large", video(second)),
        ("bad-dref-count", video(AVC1, ref_count=2)),
        ("short-url", video(AVC1, refs=box(b"url ", bytes(3)))),
    ]
    unsupported = [
        ("unknown", video(unknown)),
        ("two", video(AVC1 * 2, count=2)),
        ("unknown-second", video(AVC1 + unknown, count=2)),
        ("unknown-first", video(unknown + AVC1, count=2)),
        ("version", video(AVC1, full=1 << 24)),
        ("quicktime", audio(entry(b"mp4a", ESDS, version=1))),
        ("protected-video", video(entry(b"encv", AVCC))),
        ("protected-audio", audio(entry(b"enca", ESDS))),
        ("protection-info", video(entry(b"avc1", AVCC + box(b"sinf")))),
        ("sample-encryption", video(AVC1, extra=box(b"senc"))),
        ("external", video(AVC1, refs=box(b"url ", bytes(4) + b"other.mp4\0"))),
    ]
    for error, cases in [("Malformed", bad), ("Unsupported", unsupported)]:
        for name, item in cases:
            path = folder / name
            path.write_bytes(movie(item))
            check(exe, path, 1, error)
    print(f"{len(frames) + len(bad) + len(unsupported)} sample description cases passed.")


def generated(exe, folder):
    # The seven reference files have at most one track of each type and
    # ordinary 8-byte configuration box headers.
    cases = json.loads((Path(__file__).resolve().parents[2] / "fixtures/expected.json").read_text())["cases"]
    for name, case in cases.items():
        if case["exit"] != 0:
            continue
        path = folder / name
        data = path.read_bytes()
        lines = []
        for stream in case["stdout"]["streams"]:
            tag = stream["codec_tag_string"].encode()
            kind = {b"avc1": b"avcC", b"mp4a": b"esds"}[tag]
            start = data.index(kind) - 4
            size = struct.unpack_from(">I", data, start)[0]
            lines.append(f"{int.from_bytes(tag, 'big')} {start + 8} {start + size}")
        check(exe, path, 0, "\n".join(lines))
    print("Generated media tags and configuration intervals matched.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as directory:
        synthetic(binary, Path(directory))
    if len(sys.argv) > 2:
        generated(binary, Path(sys.argv[2]))
