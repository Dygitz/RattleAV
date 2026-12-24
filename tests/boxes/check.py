"""Run the linked Rattle test driver on synthetic box trees, including a sparse file."""

import struct
import subprocess
import sys
import tempfile
from pathlib import Path


def box(kind, body=b""):
    return struct.pack(">I4s", len(body) + 8, kind) + body


def large(kind, size):
    return struct.pack(">I4sQ", 1, kind, size)


def check(exe, path, expected):
    run = subprocess.run([exe, path], capture_output=True, text=True, timeout=10)
    # Success reports movie payload start, exclusive end, then header bytes read.
    code, output = (1, expected) if isinstance(expected, str) else (0, "%d %d %d" % expected)
    if (run.returncode, run.stdout) != (code, output + "\n"):
        raise AssertionError(f"{path.name}: expected {(code, output)}, got {run}")


def run_checks(exe, folder):
    movie = box(b"moov", box(b"trak"))
    media = box(b"mdat", b"opaque payload")
    unknown = box(b"ABCD", b"this is not a box")

    def nest(count, payload=b""):
        for _ in range(count):
            payload = box(b"trak", payload)
        return payload

    nested = nest(15)
    # At depth 16 the first sibling must not change the depth of the next.
    siblings = box(b"trak") + large(b"trak", 16)
    deeper = box(b"trak") + large(b"trak", 24) + box(b"trak")
    cases = [
        ("front", movie + media, (8, 16, 24)),
        ("back", media + movie, (len(media) + 8, len(media) + 16, 24)),
        ("unknown", unknown + movie + unknown, (len(unknown) + 8, len(unknown) + 16, 32)),
        ("unknown-child", box(b"moov", unknown), (8, 8 + len(unknown), 16)),
        ("extended", large(b"moov", 16), (16, 16, 16)),
        ("to-eof", movie + bytes(4) + b"mdat" + b"payload", (8, 16, 24)),
        ("movie-to-eof", bytes(4) + b"moov" + box(b"trak"), (8, 16, 16)),
        ("uuid", movie + box(b"uuid", bytes(16)), (8, 16, 24)),
        ("short-uuid", movie + box(b"uuid", bytes(15)), "Small"),
        ("extended-uuid", movie + large(b"uuid", 32) + bytes(16), (8, 16, 32)),
        ("uuid-width", movie + large(b"uuid", 31) + bytes(16), "Small"),
        ("nested-overflow", box(b"moov", unknown + large(b"trak", 2**64 - 1)) + media, "Truncated"),
        ("missing", media, "MissingMovie"),
        ("duplicate", movie + movie, "DuplicateMovie"),
        ("tail", movie + b"garbage", "Truncated"),
        ("short", struct.pack(">I4s", 7, b"moov"), "Small"),
        ("short-extended", large(b"moov", 15), "Small"),
        ("zero-extended", large(b"moov", 0), "Small"),
        ("missing-length", large(b"moov", 16)[:-1], "Truncated"),
        ("overflow", movie + large(b"mdat", 2**64 - 1), "Truncated"),
        ("child-truncated", box(b"moov", box(b"trak")[:-1]) + media, "Truncated"),
        ("child-too-big", box(b"moov", struct.pack(">I4s", 9, b"trak")) + media, "Truncated"),
        ("child-extended", box(b"moov", large(b"trak", 16)[:-1]) + media, "Truncated"),
        ("nested-eof", box(b"moov", bytes(4) + b"trak"), "NestedEof"),
        ("at-limit", box(b"moov", nested), (8, 128, 128)),
        ("too-deep", box(b"moov", box(b"trak", nested)), "Depth"),
        ("siblings-at-limit", box(b"moov", nest(14, siblings)), (8, 144, 144)),
        ("deep-second-sibling", box(b"moov", nest(14, deeper)), "Depth"),
    ]
    # Every incomplete extended header has enough bytes in the next top-level
    # box to finish the read. None of them belong to this parent's payload.
    header = large(b"trak", 16)
    for n in range(1, len(header)):
        partial = box(b"moov", box(b"trak") + header[:n])
        cases.append((f"short-sibling-{n}", partial + media, "Truncated"))
    for name, data, expected in cases:
        path = folder / name
        path.write_bytes(data)
        check(exe, path, expected)

    size = 5 * 1024**3 + 16
    path = folder / "sparse.mp4"
    with path.open("wb") as file:
        file.write(large(b"mdat", size))
        file.seek(size)
        file.write(movie)
    check(exe, path, (size + 8, size + 16, 32))
    print(f"{len(cases) + 1} box cases passed. Read 32 header bytes across a 5 GiB payload.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        run_checks(Path(sys.argv[1]).resolve(), Path(directory))
