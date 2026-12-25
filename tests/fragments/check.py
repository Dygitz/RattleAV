"""Exercise fragment addressing, track routing, clocks and live demuxer agreement."""
from fractions import Fraction
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from movie_cases import box, timed, track
from sample_cases import AVC1, MP4A, media


def words(*values):
    return struct.pack(">" + "I" * len(values), *(v % 2**32 for v in values))


def movie(ids=(12, 3), defaults=(3, 12)):
    empty = box(b"stsz", bytes(12))
    video = media(AVC1, extra=empty)
    audio = media(MP4A, extra=empty)
    tracks = b"".join(track(i, minf=video) if i == 12 else
                      track(i, b"soun", minf=audio, scale=48000) for i in ids)
    trex = b"".join(box(b"trex", words(0, i, 1, 20 if i == 12 else 40, 2, 0)) for i in defaults)
    return box(b"moov", timed(b"mvhd", 0, 1000, 0) + tracks + box(b"mvex", trex))


def traf(ident, dts, runs, flags=0x20000, fields=b"", extra=b""):
    head = box(b"tfhd", words(flags, ident) + fields)
    time = words(0, dts) if dts < 2**32 else words(1 << 24) + struct.pack(">Q", dts)
    return box(b"traf", head + box(b"tfdt", time) + runs + extra)


def run(flags, count, *fields):
    return box(b"trun", words(flags, count, *fields))


def fragment(seq, build, payload):
    def moof(at):
        return box(b"moof", box(b"mfhd", words(0, seq)) + build(at))
    return moof(len(moof(0)) + 8) + box(b"mdat", payload)


def read(exe, *paths):
    result = subprocess.run([exe, *paths], text=True, capture_output=True, timeout=10)
    if result.returncode or result.stderr:
        raise AssertionError((paths, result))
    return [tuple(map(int, row.split())) for row in result.stdout.splitlines()]


def synthetic(exe, root):
    source = root / "joined.mp4"
    init, segments = root / "init.mp4", root / "media.m4s"
    init.write_bytes(movie())
    # traf and trex order disagree with trak order. The audio tfhd overrides
    # all trex defaults. The second run resumes where the first one ended.
    def first(at):
        audio = traf(3, 77, run(5, 1, at, 0) + run(0, 1), 0x20038, words(30, 1, 65536))
        video = traf(12, 2**34, run(0x1000f01, 2, at + 2, 3, 2, 0, -4, 7, 1, 65536, 5))
        return audio + video
    a = fragment(4, first, b"ABabc")
    b = box(b"styp", b"example") + fragment(5, lambda at: traf(12, 2**34 + 10, run(1, 1, at)), b"de")
    segments.write_bytes(a + b)
    source.write_bytes(movie() + a + b)
    for paths, bias in [([source], len(movie())), ([init, segments], 0)]:
        pos, last = bias + len(a) - 5, bias + len(a) + len(b) - 2
        want = [
            (12, 90000, 2**34, 2**34 - 4, 3, 1, pos + 2, 2),
            (12, 90000, 2**34 + 3, 2**34 + 8, 7, 0, pos + 4, 1),
            (12, 90000, 2**34 + 10, 2**34 + 10, 20, 1, last, 2),
            (3, 48000, 77, 77, 30, 1, pos, 1),
            (3, 48000, 107, 107, 30, 0, pos + 1, 1),
        ]
        actual = read(exe, *paths)
        if actual != want:
            raise AssertionError((actual, want))

    # A negative offset from an absolute base and a large unsigned composition offset.
    data = fragment(9, lambda at: traf(12, 8, run(0x801, 1, -2, 2**32 - 1), 1,
                                      struct.pack(">Q", at + 2)), b"xy")
    segments.write_bytes(data)
    if read(exe, init, segments) != [(12, 90000, 8, 2**32 + 7, 20, 1, len(data) - 2, 2)]:
        raise AssertionError("negative data offset or unsigned composition offset")

    def one(build):
        return movie() + fragment(1, build, b"xy")

    valid = lambda at: traf(12, 0, run(1, 1, at))
    invalid = {
        "missing-default": movie(defaults=(12,)) + a,
        "duplicate-default": movie(defaults=(3, 12, 12)) + a,
        "unknown-default": movie(defaults=(3, 12, 14)) + a,
        "duplicate-id": movie(ids=(12, 12, 3)) + a,
        "unknown-track": one(lambda at: traf(99, 0, run(1, 1, at))),
        "duplicate-traf": one(lambda at: valid(at) + valid(at)),
        "duplicate-tfdt": one(lambda at: traf(12, 0, run(1, 1, at), extra=box(b"tfdt", bytes(8)))),
        "implicit-base": one(lambda at: traf(12, 0, run(1, 1, at), 0)),
        "too-early": one(lambda at: traf(12, 0, run(1, 1, at - 1))),
        "too-late": one(lambda at: traf(12, 0, run(1, 1, at + 1))),
        "underflow": one(lambda at: traf(12, 0, run(1, 1, -2**31))),
        "overflow": one(lambda at: traf(12, 0, run(1, 1, 1), 1, bytes([255]) * 8)),
        "clock-overflow": one(lambda at: traf(12, 2**64 - 1, run(1, 1, at))),
        "zero-duration": one(lambda at: traf(12, 0, run(0x101, 1, at, 0))),
        "zero-size": one(lambda at: traf(12, 0, run(0x201, 1, at, 0))),
        "conflict": one(lambda at: traf(12, 0, run(0x405, 1, at, 0, 0))),
        "short-run": one(lambda at: traf(12, 0, run(0x101, 1, at))),
        "padded-run": one(lambda at: traf(12, 0, run(1, 1, at, 0))),
        "budget": one(lambda at: traf(12, 0, run(1, 2**32 - 1, at))),
        "backwards-clock": movie() + a + fragment(5, valid, b"ab"),
        "repeated-seq": movie() + a + a,
        "encrypted": one(lambda at: traf(12, 0, run(1, 1, at), extra=box(b"senc"))),
        "late-truncation": source.read_bytes()[:-1],
        "init-only": movie(),
        "missing-mdat": one(valid)[:-10],
    }
    for label, blob in invalid.items():
        source.write_bytes(blob)
        result = subprocess.run([exe, source], capture_output=True, timeout=10)
        if result.returncode != 1 or result.stdout or not result.stderr:
            raise AssertionError((label, result))
    print(f"Checked joined and separate fragment inputs and {len(invalid)} rejections.")


def compare(exe, path, primed=False):
    data = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=index,id,time_base,duration_ts:packet=stream_index,dts,pts,duration,flags,pos,size",
        "-of", "json", path,
    ], timeout=20))
    expected = []
    for stream in data["streams"]:
        packets = [p for p in data["packets"] if p["stream_index"] == stream["index"]]
        clock = Fraction(stream["time_base"])
        if clock.numerator != 1 or not packets:
            raise AssertionError(f"{path}: unexpected stream {stream}")
        for i, p in enumerate(packets):
            if primed:
                # On this gap-free, zero-origin input, demuxed DTS deltas and
                # the stream end include AAC priming and the shortened tail.
                # ffprobe may report nominal codec durations for those packets.
                end = packets[i + 1]["dts"] if i + 1 < len(packets) else stream["duration_ts"]
                duration = end - p["dts"]
            else:
                duration = p["duration"]
            expected.append((int(stream["id"], 16), clock.denominator, p["dts"], p["pts"],
                             duration, int("K" in p["flags"]), int(p["pos"]), int(p["size"])))
    actual = read(exe, path)
    if len(actual) != len(expected):
        raise AssertionError(f"{path}: {len(actual)} packets, expected {len(expected)}")
    for i, (got, want) in enumerate(zip(actual, expected)):
        if got != want:
            raise AssertionError(f"{path} packet {i}: {got}, expected {want}")
    print(f"{path.name}: {len(actual)} packet clocks, flags and byte ranges matched ffprobe.")
    return actual


def generated(exe, root, fixtures):
    compare(exe, fixtures / "fragmented.mp4")
    for audio in (False, True):
        source = fixtures / ("pair-end.mp4" if audio else "video-end.mp4")
        output = root / ("primed.mp4" if audio else "two-video.mp4")
        flags = "+empty_moov+frag_keyframe" + ("" if audio else "+default_base_moof")
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-i", source, "-map", "0:v",
            "-map", "0:a" if audio else "0:v", "-c", "copy", "-movflags", flags,
            "-frag_duration", "300000", "-streamid", "0:12", "-streamid", "1:3",
            "-use_stream_ids_as_track_ids", "1", output,
        ], check=True, timeout=30)
        blob = output.read_bytes()
        if blob.count(b"moof") < 2 or blob.count(b"traf") <= blob.count(b"moof"):
            raise AssertionError("expected multiple fragments with multiple track fragments")
        rows = compare(exe, output, primed=audio)
        if {r[0] for r in rows} != {12, 3}:
            raise AssertionError("expected two nonconsecutive track IDs")
        if not audio:
            cut = blob.index(b"moof") - 4
            init, media = root / "header.mp4", root / "part.m4s"
            init.write_bytes(blob[:cut])
            media.write_bytes(blob[cut:])
            shifted = [(*r[:6], r[6] - cut, r[7]) for r in rows]
            if read(exe, init, media) != shifted:
                raise AssertionError("separate media file offsets differ from joined file")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(sys.argv[1]).resolve()
        synthetic(binary, Path(tmp))
        if len(sys.argv) > 2:
            generated(binary, Path(tmp), Path(sys.argv[2]))
