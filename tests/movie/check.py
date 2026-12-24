"""Build small MP4 header trees, optionally checking the generated media as well."""

import struct
import subprocess
import sys
import tempfile
from pathlib import Path


def box(kind, body=b""):
    return struct.pack(">I4s", len(body) + 8, kind) + body


def timed(kind, version, word, ticks, language=0x55C4):
    """FullBox with the declared width. Unused fields are zero for these tests."""
    width = 8 if version == 1 else 4
    payload = bytes([version, 0, 0, 0]) + bytes(width * 2) + struct.pack(">I", word)
    if kind == b"tkhd":
        payload += bytes(4)
    payload += ticks.to_bytes(width, "big")
    if kind == b"mdhd":
        payload += struct.pack(">HH", language, 0)
    size = {b"mvhd": 100, b"tkhd": 84, b"mdhd": 24}[kind]
    return box(kind, payload.ljust(size + (12 if version == 1 else 0), b"\0"))


def hdlr(handler, version=0):
    return box(b"hdlr", bytes([version]) + bytes(7) + handler + bytes(13))


def track(id, handler=b"vide", *, minf=b"", edts=b"", scale=90000, duration=90000,
          version=0, track_duration=1000, language=0x55C4):
    head = timed(b"tkhd", version, id, track_duration)
    clock = timed(b"mdhd", version, scale, duration, language)
    return box(b"trak", head + edts + box(b"mdia", clock + hdlr(handler) + minf))


def movie(*tracks, scale=1000, duration=1000, version=0):
    head = timed(b"mvhd", version, scale, duration)
    return box(b"moov", head + b"".join(tracks)) + box(b"mdat", b"ignored")


def check(exe, path, expected):
    run = subprocess.run([exe, path], text=True, capture_output=True, timeout=10)
    code = 0 if isinstance(expected, list) else 1
    lines = expected if code == 0 else [expected]
    if (run.returncode, run.stdout.splitlines(), run.stderr) != (code, lines, ""):
        raise AssertionError(f"{path.name}: expected {(code, lines)}, got {run}")


# Expected columns are ID, handler, language, track duration, media scale and duration.
def video(id):
    return f"{id} 1986618469 21956 Some(1000) 90000 Some(90000)"


def audio(id):
    return f"{id} 1936684398 21956 Some(1000) 48000 Some(49024)"


def ok(*tracks, header="1000 Some(1000)"):
    return [f"{header} {len(tracks)}", *tracks]


def synthetic(exe, folder):
    v = track(71)
    a = track(4, b"soun", scale=48000, duration=49024)
    skip = box(b"free", b"ignored")
    mvhd = timed(b"mvhd", 0, 1000, 1000)
    tkhd = timed(b"tkhd", 0, 71, 1000)
    mdhd = timed(b"mdhd", 0, 90000, 90000)
    handler = hdlr(b"vide")
    mdia = box(b"mdia", mdhd + handler)
    mdat = box(b"mdat")
    max32, max64 = 2**32 - 1, 2**64 - 1

    def with_media(contents):
        return box(b"trak", tkhd + box(b"mdia", contents))

    def missing(kind):
        return f"MissingHeader({int.from_bytes(kind, 'big')})"

    cases = [
        ("video", movie(v), ok(video(71))),
        ("audio", movie(a), ok(audio(4))),
        ("video-first", movie(v, a), ok(video(71), audio(4))),
        ("audio-first", movie(a, v), ok(audio(4), video(71))),
        ("three", movie(track(9), skip, v, a), ok(video(9), video(71), audio(4))),
        ("back", mdat + box(b"moov", skip + v + a + mvhd), ok(video(71), audio(4))),
        ("mixed-order", movie(box(b"trak", box(b"mdia", handler + skip + mdhd) + tkhd)), ok(video(71))),
        ("wide", movie(track(max32, version=1, duration=2**40, track_duration=max32, language=5575),
                       version=1, duration=2**39),
         ok("4294967295 1986618469 5575 Some(4294967295) 90000 Some(1099511627776)",
            header="1000 Some(549755813888)")),
        ("unknown32", movie(track(1, track_duration=max32, duration=max32), duration=max32),
         ok("1 1986618469 21956 None 90000 None", header="1000 None")),
        ("unknown64", movie(track(1, version=1, track_duration=max64, duration=max64),
                            version=1, duration=max64),
         ok("1 1986618469 21956 None 90000 None", header="1000 None")),
        ("zero-duration", movie(track(1, duration=0, track_duration=0), duration=0),
         ok("1 1986618469 21956 Some(0) 90000 Some(0)", header="1000 Some(0)")),
        ("no-media", box(b"moov", mvhd + v), "MissingMedia"),
        ("no-tracks", movie(), "NoTracks"),
        ("duplicate-id", movie(a, v, track(4)), "DuplicateId"),
        # Changing header width or handler must not reset the set of track IDs.
        ("duplicate-across-versions",
         movie(track(max32), a, track(max32, b"soun", version=1, scale=48000)), "DuplicateId"),
        ("late-zero-clock", movie(v, skip, track(4, b"soun", version=1, scale=0)), "ZeroTimescale"),
        ("conflicting-handlers", movie(a, with_media(mdhd + handler + hdlr(b"soun"))),
         "Box(DuplicateChild)"),
        # The same 32 one-bits have different meanings in v0 and v1 durations.
        ("mixed-sentinels", movie(track(1, duration=max32), track(2, version=1, duration=max32)),
         ok("1 1986618469 21956 Some(1000) 90000 None",
            "2 1986618469 21956 Some(1000) 90000 Some(4294967295)")),
        ("zero-id", movie(v, track(0)), "ZeroId"),
        ("movie-scale", movie(v, scale=0), "ZeroTimescale"),
        ("media-scale", movie(track(1, scale=0)), "ZeroTimescale"),
        ("unsupported-track", movie(v, track(3, b"text")), "UnsupportedHandler"),
        ("late-fragment", movie(v) + box(b"moof"), "Fragmented"),
        ("extends", movie(v, box(b"mvex")), "Fragmented"),
        ("movie-version", movie(v, version=2), "UnsupportedVersion"),
        ("track-version", movie(track(1, version=2)), "UnsupportedVersion"),
        ("media-version", movie(with_media(timed(b"mdhd", 2, 1, 1) + handler)), "UnsupportedVersion"),
        ("handler-version", movie(with_media(mdhd + hdlr(b"vide", 1))), "UnsupportedVersion"),
        ("missing-mvhd", mdat + box(b"moov", v), missing(b"mvhd")),
        ("missing-tkhd", movie(box(b"trak", mdia), a), missing(b"tkhd")),
        ("missing-mdia", movie(box(b"trak", tkhd), a), missing(b"mdia")),
        ("missing-mdhd", movie(with_media(handler), a), missing(b"mdhd")),
        ("missing-hdlr", movie(with_media(mdhd), a), missing(b"hdlr")),
        ("double-mvhd", movie(v, mvhd), "Box(DuplicateChild)"),
        ("double-tkhd", movie(box(b"trak", tkhd + mdia + tkhd)), "Box(DuplicateChild)"),
        ("double-mdia", movie(box(b"trak", tkhd + mdia + mdia)), "Box(DuplicateChild)"),
        ("double-mdhd", movie(with_media(mdhd + handler + mdhd)), "Box(DuplicateChild)"),
        ("double-hdlr", movie(with_media(handler + mdhd + handler)), "Box(DuplicateChild)"),
        ("short-mvhd", box(b"moov", box(b"mvhd", bytes(99)) + v) + mdat, "ShortHeader"),
        ("short-wide-tkhd", movie(box(b"trak", box(b"tkhd", b"\x01" + bytes(94)) + mdia)), "ShortHeader"),
        ("short-wide-mdhd", movie(with_media(box(b"mdhd", b"\x01" + bytes(34)) + handler)), "ShortHeader"),
        # The bytes after each boundary are present. They belong to a sibling.
        ("short-mdhd", movie(with_media(box(b"mdhd", mdhd[8:-1]) + handler), a), "Box(Truncated)"),
        ("short-hdlr", movie(with_media(mdhd + box(b"hdlr", handler[8:31])), a), "Box(Truncated)"),
        ("escaped-mdia", movie(box(b"trak", tkhd + mdia[:-1]), a), "Box(Truncated)"),
        ("escaped-trak", movie(box(b"trak", tkhd + mdia + b"x"), a), "Box(Truncated)"),
    ]
    for name, data, expected in cases:
        path = folder / name
        path.write_bytes(data)
        check(exe, path, expected)
    print(f"{len(cases)} synthetic movie cases passed.")


def generated(exe, folder):
    for layout in ("front", "end"):
        check(exe, folder / f"audio-{layout}.mp4", ok(audio(1)))
        check(exe, folder / f"video-{layout}.mp4", ok(video(1)))
        check(exe, folder / f"pair-{layout}.mp4", ok(video(1), audio(2)))
    check(exe, folder / "audio-first.mp4", ok(audio(1), video(2)))
    check(exe, folder / "fragmented.mp4", "Fragmented")
    check(exe, folder / "truncated.mp4", "Box(Truncated)")
    print("All nine generated movie cases passed.")


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder:
        synthetic(exe, Path(folder))
    if len(sys.argv) > 2:
        generated(exe, Path(sys.argv[2]))
