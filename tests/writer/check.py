"""Read rebuilt offsets independently and compare them with actual payload bytes."""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from inputs import box, header, pair, sparse, stream
from reference import packets, sparse_audio


def boxes(data):
    at = 0
    while at < len(data):
        size, tag = struct.unpack_from(">I4s", data, at)
        width = 8
        if size == 1:
            size, = struct.unpack_from(">Q", data, at + 8)
            width = 16
        if not width <= size <= len(data) - at:
            raise AssertionError(f"{tag!r} at {at} has invalid size {size}")
        yield tag, data[at + width:at + size]
        at += size


def child(data, tag):
    value, = [body for kind, body in boxes(data) if kind == tag]
    return value


def inspect(data, tracks, wide):
    """Walk every output chunk without using RattleAV or looking for tag substrings."""
    top = list(boxes(data))
    if [tag for tag, _ in top] != [b"ftyp", b"mdat", b"moov"]:
        raise AssertionError("expected one ftyp, mdat and moov")
    media, movie = top[1][1], top[2][1]
    records = [body for tag, body in boxes(movie) if tag == b"trak"]
    if len(records) != len(tracks):
        raise AssertionError("track count changed")
    first = len(data) - len(movie) - 8 - len(media)
    at = first
    for record, (ident, samples) in zip(records, tracks):
        tkhd = child(record, b"tkhd")
        actual, = struct.unpack_from(">I", tkhd, 20 if tkhd[0] else 12)
        if actual != ident:
            raise AssertionError(f"expected track {ident}, found {actual}")
        stbl = child(child(child(record, b"mdia"), b"minf"), b"stbl")
        offsets = child(stbl, b"co64" if wide else b"stco")
        count = len(samples)
        if offsets[:8] != struct.pack(">II", 0, count):
            raise AssertionError("wrong offset count")
        positions = struct.unpack(f">{count}{'Q' if wide else 'I'}", offsets[8:])
        lengths = child(stbl, b"stsz")
        flags, fixed, n = struct.unpack_from(">III", lengths)
        if flags or n != count:
            raise AssertionError("wrong sample count")
        sizes = [fixed] * count if fixed else struct.unpack(f">{count}I", lengths[12:])
        mapping = child(stbl, b"stsc")
        expected = struct.pack(">IIIII", 0, 1, 1, 1, 1) if count else bytes(8)
        if mapping != expected:
            raise AssertionError("expected one sample per chunk")
        for i, (pos, size, payload) in enumerate(zip(positions, sizes, samples)):
            if (pos, size, data[pos:pos + size]) != (at, len(payload), payload):
                raise AssertionError(f"track {ident}, sample {i} has wrong range or contents")
            at += size
    if at != first + len(media):
        raise AssertionError("unreferenced bytes in mdat")


def write(exe, src, dst, wide=False):
    result = subprocess.run([exe, src, dst] + (["wide"] if wide else []),
                            capture_output=True, timeout=20)
    if result.returncode:
        raise AssertionError(f"{src.name}: {result}")
    return dst.read_bytes()


def synthetic(exe, root):
    expected = [(53, [b"bb", b"aa"]), (12, [b"CDE", b"VXYZ"])]
    source = root / "pair.mp4"
    source.write_bytes(pair(extra=box(b"zzzz", b"drop-me")))
    for wide in (False, True):
        dst = root / f"pair-{wide}.mp4"
        result = write(exe, source, dst, wide)
        inspect(result, expected, wide)
        if b"drop-me" in result or result != write(exe, source, root / f"again-{wide}", wide):
            raise AssertionError("unexpected metadata or nondeterministic output")
        if write(exe, dst, root / f"repeat-{wide}", wide) != result:
            raise AssertionError("the writer did not reproduce its own output")

    before = header(stream(4, [0], [4]))
    start = len(before) + 8
    eof = header(stream(4, [start], [4])) + bytes(4) + b"mdat" + b"last"
    for name, data, tracks in [
        ("eof", eof, [(4, [b"last"])]),
        ("empty", box(b"mdat") + header(stream(2, [], [])), [(2, [])]),
        ("split", box(b"mdat", b"one") + box(b"mdat", b"two") +
         header(stream(3, [19, 8], [3, 3])), [(3, [b"two", b"one"])]),
    ]:
        source.write_bytes(data)
        inspect(write(exe, source, root / name), tracks, False)
    sparse(source, 131073)
    inspect(write(exe, source, root / "multi-buffer"), [(1, [bytes(131073)])], False)

    # Even failures at the last sample of the second track must precede output creation.
    invalid = {
        "video-flags": pair().replace(b"vmhd" + bytes(3) + b"\x01", b"vmhd" + bytes(4)),
        "audio-version": pair().replace(b"smhd" + bytes(4), b"smhd" + bytes([1, 0, 0, 0])),
        "missing-vmhd": pair().replace(b"vmhd", b"free"),
        "missing-smhd": pair().replace(b"smhd", b"free"),
        "group": pair(extra=box(b"sgpd", bytes(4) + b"seig")),
        "short": eof[:-1], "missing-end": pair()[:-1], "fragment": pair() + box(b"moof"),
        "external": pair(refs=box(b"url ", bytes(4) + b"remote\\0")),
        "subtitle": pair(handler=b"text"), "aux-offset": pair(extra=box(b"saio")),
        "encrypted": pair(extra=box(b"senc")), "count": pair(stts=box(b"stts", bytes(8))),
        "late-range": box(b"mdat", b"abc") + header(stream(1, [8], [1]), stream(2, [9, 10], [1, 2])),
    }
    for name, data in invalid.items():
        source.write_bytes(data)
        out = root / name
        result = subprocess.run([exe, source, out], capture_output=True, timeout=10)
        if result.returncode != 1 or out.exists():
            raise AssertionError(f"{name}: expected rejection before opening output, got {result}")
    print("Writer layout, determinism, EOF and preflight checks passed.")


def generated(exe, root, fixtures):
    large = root / "sparse.mp4"
    sparse_audio(fixtures / "audio-end.mp4", large)
    files = [fixtures / name for name in ("pair-front.mp4", "pair-end.mp4", "audio-first.mp4",
                                          "audio-front.mp4", "video-end.mp4")] + [large]
    for src in files:
        tracks = {}
        with src.open("rb") as f:
            for track, pos, size in packets(src):
                f.seek(pos)
                tracks.setdefault(track, []).append(f.read(size))
        for wide in (False, True):
            out = root / f"{src.stem}-{wide}-out.mp4"
            data = write(exe, src, out, wide)
            inspect(data, list(tracks.items()), wide)
            actual = [(tid, data[pos:pos + size]) for tid, pos, size in packets(out)]
            if actual != [(tid, sample) for tid, values in tracks.items() for sample in values]:
                raise AssertionError(f"{out.name}: ffprobe packet mismatch")
    print(f"ffprobe reopened {2 * len(files)} outputs with matching packet bytes.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        synthetic(binary, Path(tmp))
        if len(sys.argv) > 2:
            generated(binary, Path(tmp), Path(sys.argv[2]))
