"""Check the planner independently of filesystem publication and HLS playback."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from aac_cases import asc, record as esds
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


def paired(*, audio_first=False, rate=48000, config=asc(3, 2)):
    brands = box(b"ftyp", b"iso6" + words(0) + b"iso6")
    empty = box(b"stsz", bytes(12))
    video = track(17, duration=0, track_duration=0, minf=media(
        entry(b"avc1", box(b"avcC", CONFIG)), extra=empty))
    audio = track(3, b"soun", scale=rate, duration=0, track_duration=0, minf=media(
        entry(b"mp4a", box(b"esds", esds(config))), extra=empty))
    tracks = audio + video if audio_first else video + audio
    defaults = box(b"trex", words(0, 3, 1, 1024, 2, 0)) + box(
        b"trex", words(0, 17, 1, 1920, len(IDR), 0))
    return brands + box(b"moov", timed(b"mvhd", 0, 1000, 0) + tracks + box(b"mvex", defaults))


def pair_segment(seq, vd, ad, *, video=IDR, vt=1920, durations=(1024,),
                 audio_first=False, reorder=False, overlap=0, flags=0, cto=0):
    audio = b"aa" * len(durations)

    def build(at):
        vp = at + (len(audio) if audio_first else 0)
        ap = at + (0 if audio_first else len(video)) + overlap
        v = traf(17, vd, run(0x101, 1, vp, vt))
        fields = [item for n in durations for item in (n, flags, cto)]
        a = traf(3, ad, run(0xd01, len(durations), ap, *fields))
        return a + v if reorder else v + a

    return fragment(seq, build, audio + video if audio_first else video + audio)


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
    # The first video duration includes 1,024 audio ticks of priming.
    # All three orders (movie, traf, physical payload) may be independent.
    for audio_first in [True, False]:
        f = paired(audio_first=audio_first)
        body = pair_segment(31, 0, 0, vt=3840, durations=(1024, 1024),
                            audio_first=True, reorder=not audio_first)
        tail = pair_segment(32, 3840, 2048, vt=960, durations=(512,), reorder=audio_first)
        result = invoke(f + body + tail)
        if not result.startswith(f"0 {len(f)} 90000\n") or not result.endswith(
                "#EXTINF:0.042667,\nseg-31.m4s\n#EXTINF:0.010666,\nseg-32.m4s\n#EXT-X-ENDLIST\n"):
            raise AssertionError(result)

    # ±1,024 audio ticks are allowed. One more video tick of skew is not.
    f = paired()
    invoke(f + pair_segment(1, 0, 0, vt=3840))
    invoke(f + pair_segment(1, 0, 0, durations=(1024, 1024)))
    start = f + pair_segment(1, 0, 0)
    match = pair_segment(1, 0, 0)
    bad.update({
        "wrong-audio-clock": paired(rate=44100) + match,
        "short-frame-config": paired(config=asc(3, flags=4)) + match,
        "unsupported-frequency": paired(rate=32000, config=asc(5)) + match,
        "unsupported-codec": paired(config=asc(3, profile=1)) + match,
        "audio-gap": start + pair_segment(2, 1920, 1025),
        "audio-missing": start + segment(2, 1920, duration=1920),
        "audio-not-sync": f + pair_segment(1, 0, 0, flags=65536),
        "audio-reordered": f + pair_segment(1, 0, 0, cto=3),
        "audio-long-frame": f + pair_segment(1, 0, 0, durations=(1025,)),
        "audio-midstream-short": f + pair_segment(1, 0, 0, durations=(512, 1024)),
        "audio-early-tail": f + pair_segment(1, 0, 0, durations=(512,)) + pair_segment(2, 1920, 512),
        "audio-first-predicted": f + pair_segment(1, 0, 0, audio_first=True, video=P),
        "audio-leads": f + pair_segment(1, 0, 0, vt=1919, durations=(1024, 1024)),
        "audio-lags": f + pair_segment(1, 0, 0, vt=3841),
        "audio-overlap": f + pair_segment(1, 0, 0, overlap=-1),
        "cumulative-drift": f + pair_segment(1, 0, 0, vt=3000) + pair_segment(2, 3000, 1024, vt=3000),
    })
    for label, source in bad.items():
        try:
            invoke(source, ok=False)
        except AssertionError as error:
            raise AssertionError(label) from error
    print(f"Checked HLS ranges, sequence, cumulative rounding, 64-bit DTS and {len(bad)} rejections.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp) / "input.mp4")
