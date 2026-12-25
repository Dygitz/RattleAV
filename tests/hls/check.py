"""Check the planner independently of filesystem publication and HLS playback."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from avc_cases import picture, record, sequence
from fragments_cases import fragment, run, traf, words
from movie_cases import box, timed, track
from sample_cases import entry, media


def nal(data):
    return words(len(data)) + data


# Framing and slice prefixes only. Playback tests supply real access units.
IDR = nal(b"\x65\x88\x84")
P = nal(b"\x41\x9a\x3b")
AUD = nal(b"\x09\xf0")
CONFIG = record(sequence())


def init(rate=3, brand=b"iso6", avcc=CONFIG, before=False, movie_ticks=0,
         track_ticks=0, media_ticks=0):
    brands = box(b"ftyp", b"iso5" + words(0) + b"iso5" + brand)
    header = timed(b"mvhd", 0, 1000, movie_ticks)
    sample = entry(b"avc1", box(b"avcC", avcc))
    table = media(sample, extra=box(b"stsz", bytes(12)))
    video = track(17, minf=table, scale=rate, duration=media_ticks, track_duration=track_ticks)
    extension = box(b"mvex", box(b"trex", words(0, 17, 1, 1, len(IDR), 0)))
    return brands + box(b"moov", header + (extension + video if before else video + extension))


def segment(seq, dts, duration=1, payload=IDR, *, flags=0, cto=0, padding=b""):
    def build(at):
        return traf(17, dts, run(0xf01, 1, at, duration, len(payload), flags, cto))
    return fragment(seq, build, payload + padding)


def check(exe, path):
    def invoke(source, ok=True):
        path.write_bytes(source)
        result = subprocess.run([exe, path], capture_output=True, text=True, timeout=15)
        if ok:
            if result.returncode or result.stderr:
                raise AssertionError(result)
            return result.stdout
        if result.returncode != 1 or result.stdout or not result.stderr:
            raise AssertionError(result)

    # Adjacent endpoints rounded separately carry the leftover microsecond
    # into the second EXTINF. The last segment tests a non-integral target.
    header = init()
    segs = [segment(20, 0, payload=AUD + IDR), segment(21, 1),
            segment(22, 2, payload=nal(b"\x65\xb8\x80")),
            fragment(23, lambda at: traf(17, 3, run(0x101, 2, at, 2, 3)), IDR + P)]
    expected = f"0 {len(header)} 3\n"
    offset = len(header)
    for i, part in enumerate(segs):
        expected += f"{offset} {offset + len(part)} {20 + i} {5 if i == 3 else 1}\n"
        offset += len(part)
    expected += """#EXTM3U
#EXT-X-VERSION:7
#EXT-X-TARGETDURATION:2
#EXT-X-MEDIA-SEQUENCE:20
#EXT-X-PLAYLIST-TYPE:VOD
#EXT-X-INDEPENDENT-SEGMENTS
#EXT-X-MAP:URI="init.mp4"
#EXTINF:0.333333,
seg-20.m4s
#EXTINF:0.333334,
seg-21.m4s
#EXTINF:0.333333,
seg-22.m4s
#EXTINF:1.666667,
seg-23.m4s
#EXT-X-ENDLIST
"""
    output = invoke(header + b"".join(segs) + box(b"mfra"))
    if output != expected:
        raise AssertionError((output, expected))

    big = 2**31
    wide = invoke(init(rate=big) + segment(1, 0, big) + segment(2, big, big)
                  + segment(3, 2 * big, big))
    if wide.count("#EXTINF:1.000000,") != 3 or "#EXT-X-TARGETDURATION:1\n" not in wide:
        raise AssertionError(wide)

    def absolute(at):
        return traf(17, 0, run(0, 1), 1, struct.pack(">Q", len(header) + at))

    first = header + segs[0]
    bad = {
        "incompatible-brand": init(brand=b"mp41") + segs[0],
        "movie-duration": init(movie_ticks=10) + segs[0],
        "track-duration": init(track_ticks=10) + segs[0],
        "media-duration": init(media_ticks=10) + segs[0],
        "early-mvex": init(before=True) + segs[0],
        "short-size": init(avcc=record(sequence(), length=253)) + segs[0],
        "wrong-pps": init(avcc=record(sequence(), pps=(picture(ident=1),))) + segs[0],
        "multiple-pps": init(avcc=record(sequence(), pps=(picture(), picture(ident=1)))) + segs[0],
        "absolute-address": header + fragment(1, absolute, IDR),
        "no-fragment": header,
        "nonzero-origin": header + segs[1],
        "gap": first + segment(21, 2),
        "nonconsecutive-sequence": first + segment(22, 1),
        "unsynchronized": first + segment(21, 1, flags=65536),
        "reordered": first + segment(21, 1, cto=1),
        "unused-media": first + segment(21, 1, padding=b"x"),
        "microsecond-underflow": init(rate=3000000) + segs[0],
        "extra-box": first + box(b"free"),
        "too-many-segments": header + b"".join(segment(i, i) for i in range(4097)),
    }
    for label, payload in {
        "false-sync": P, "missing-idr": AUD, "zero-size": words(0) + IDR,
        "too-long": words(4) + b"\x65\x88\x80", "too-short": nal(b"\x65\x88"),
        "trailing-byte": IDR + b"x", "too-many-nals": AUD * 64 + IDR,
        "multiple-slices": IDR + IDR, "in-band-sps": nal(sequence()) + IDR,
        "forbidden-bit": nal(b"\xe5\x88\x84"), "nonreference-idr": nal(b"\x05\x88\x84"),
        "predicted-idr": nal(b"\x65\x9a\x3b"), "missing-pps": nal(b"\x65\x88\x40"),
    }.items():
        bad[label] = first + segment(21, 1, payload=payload)
    for label, source in bad.items():
        try:
            invoke(source, ok=False)
        except AssertionError as error:
            raise AssertionError(label) from error
    print(f"Checked HLS ranges, sequence, cumulative rounding, 64-bit DTS and {len(bad)} rejections.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp) / "input.mp4")
