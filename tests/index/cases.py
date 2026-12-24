"""Small MP4s with known absolute offsets. The first mdat payload starts at 8."""
import struct
import subprocess

from movie_cases import box, timed, track
from sample_cases import AVC1, MP4A, media, table


def rows(tag, values, fmt, full=0):
    return table(tag, b"".join(struct.pack(">" + fmt, *row) for row in values),
                 len(values), full)


def mapping(*runs):
    return rows(b"stsc", runs, "III")


def offsets(*positions, wide=False):
    return rows(b"co64" if wide else b"stco", [(x,) for x in positions], "Q" if wide else "I")


def sizes(*values):
    return box(b"stsz", struct.pack(">III", 0, 0, len(values)) +
               b"".join(struct.pack(">I", x) for x in values))


def constant(size, count):
    return box(b"stsz", struct.pack(">III", 0, size, count))


def stream(tables, ident=23, *, audio=False, **kwargs):
    data = media(MP4A if audio else AVC1, extra=tables)
    return track(ident, b"soun" if audio else b"vide", minf=data, **kwargs)


def header(*tracks):
    return box(b"moov", timed(b"mvhd", 0, 1000, 1000) + b"".join(tracks))


def check(exe, path, data, expected):
    path.write_bytes(data)
    run = subprocess.run([exe, path], capture_output=True, text=True, timeout=10)
    if isinstance(expected, str):
        # A late error may follow already validated samples. A crash is never a rejection.
        if run.returncode != 1 or run.stderr.splitlines() != [expected]:
            raise AssertionError(f"{path.name}: expected rejection {expected}, got {run}")
    else:
        actual = [tuple(map(int, line.split())) for line in run.stdout.splitlines()]
        if run.returncode or run.stderr or actual != expected:
            raise AssertionError(f"{path.name}: expected {expected}, got {run}")
