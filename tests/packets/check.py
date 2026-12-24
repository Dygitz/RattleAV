"""Check decode-order expansion, translated timestamps and sync sample numbering."""
import sys
import tempfile
from pathlib import Path

from cases import box, check, constant, header, mapping, offsets, rows, sizes, stream, table
from timing_cases import edits


def runs(*entries, tag=b"stts", version=0):
    return rows(tag, entries, "Ii" if version == 1 else "II", version << 24)


def composition(*entries, version=0):
    return runs(*entries, tag=b"ctts", version=version)


def sync(*numbers):
    return rows(b"stss", [(n,) for n in numbers], "I")


def indexed(n, timing, *, start=8, ident=23, **kwargs):
    chunks = mapping((1, n, 1)) + offsets(start) if n else mapping() + offsets()
    return stream(chunks + constant(1, n) + timing, ident, **kwargs)


def synthetic(exe, folder):
    tested = 0
    media = box(b"mdat", bytes(12))

    def case(name, n, timing, expected, **kwargs):
        nonlocal tested
        data = media + header(indexed(n, timing, **kwargs))
        if isinstance(expected, list):
            expected = [(*row, 8 + i, 1) for i, row in enumerate(expected)]
        check(exe, folder / name, data, expected)
        tested += 1

    top = 2**32 - 1
    steady = runs((3, 10))
    case("empty", 0, runs() + composition() + sync(), [])
    case("all-sync", 3, steady, [(23, 0, 0, 10, 1), (23, 10, 10, 10, 1), (23, 20, 20, 10, 1)])
    case("none-sync", 1, runs((1, 1)) + sync(), [(23, 0, 0, 1, 0)])
    case("variable", 4, runs((2, 4), (1, 2), (1, 9)) + sync(1, 4),
         [(23, 0, 0, 4, 1), (23, 4, 4, 4, 0), (23, 8, 8, 2, 0), (23, 10, 10, 9, 1)])
    case("reorder", 3, steady + composition((1, 20), (2, -10), version=1) + sync(2),
         [(23, 0, 20, 10, 0), (23, 10, 0, 10, 1), (23, 20, 10, 10, 0)])
    case("signed-extremes", 2, runs((2, 1)) + composition((1, -2**31), (1, 2**31 - 1), version=1),
         [(23, 0, -2**31, 1, 1), (23, 1, 2**31, 1, 1)])
    case("unsigned", 2, composition((2, top)) + runs((2, top)),
         [(23, 0, top, top, 1), (23, top, 2 * top, top, 1)])
    case("zero-duration", 2, runs((1, 0), (1, 4)), [(23, 0, 0, 0, 1), (23, 0, 0, 4, 1)])
    case("priming", 2, runs((2, 1024)), [(23, -1024, -1024, 1024, 1), (23, 0, 0, 1024, 1)],
         audio=True, scale=48000, edts=edits((1000, 1024)))
    # 5 movie ticks become 220.5 audio ticks, rounded to 221, then subtract 80.
    case("delayed", 1, runs((1, 2)), [(23, 141, 141, 2, 1)],
         audio=True, scale=44100, edts=edits((5, -1), (1, 80)))
    case("wide-edit", 1, runs((1, 4)) + composition((1, 2)), [(23, -2**34, 2 - 2**34, 4, 1)],
         edts=edits((4, 2**34), version=1))

    bad = {
        "missing-stts": b"",
        "duplicate-stts": steady * 2,
        "duplicate-ctts": steady + composition((3, 0)) * 2,
        "duplicate-stss": steady + sync(2) * 2,
        "zero-stts-run": runs((3, 1), (0, 1)),
        "zero-ctts-run": steady + composition((0, 2), (3, 1)),
        "zero-sync": steady + sync(0),
        "past-sync": steady + sync(4),
        "duplicate-sync": steady + sync(2, 2),
        "decreasing-sync": steady + sync(3, 1),
        "short-stts": table(b"stts", bytes(7)),
        "short-ctts": steady + table(b"ctts", bytes(7)),
        "short-stss": steady + table(b"stss", bytes(3)),
        "huge-table": table(b"stts", b"", top),
        "extra-row": table(b"stts", bytes(16)),
        "flags": steady + table(b"stss", bytes(4), full=1),
    }
    for name, timing in bad.items():
        case(name, 3, timing, "Malformed")
    for tag, version in [(b"stts", 1), (b"ctts", 2), (b"stss", 1)]:
        prefix = b"" if tag == b"stts" else steady
        case("future-" + tag.decode(), 3, prefix + table(tag, b"", 0, version << 24), "Unsupported")
    for n, entries in enumerate([(), ((2, 1),), ((4, 1),), ((3, 1), (1, 2)), ((top, 1), (4, 1))]):
        case(f"decode-count-{n}", 3, runs(*entries), "CountMismatch")
        case(f"composition-count-{n}", 3, steady + composition(*entries), "CountMismatch")
    case("two-edits", 3, steady, "Unsupported", edts=edits((1, 0), (1, 1)))
    case("invalid-edit", 3, steady, "Malformed", edts=edits((1, 0), tail=b"x"))
    case("delay-overflow", 3, steady, "Overflow", edts=edits((2**64 - 1, -1), (1, 0), version=1))

    # A second track starts at its own decode origin even when the first had an edit.
    data = media + header(indexed(2, runs((2, 3)), edts=edits((1, 2))),
                          indexed(1, runs((1, 7)), audio=True, start=10, ident=81))
    check(exe, folder / "independent", data,
          [(23, -2, -2, 3, 1, 8, 1), (23, 1, 1, 3, 1, 9, 1), (81, 0, 0, 7, 1, 10, 1)])

    # Chunk, duration and composition runs change on different samples.
    layout = mapping((1, 2, 1), (2, 1, 1)) + sizes(1, 3, 2, 4) + offsets(14, 18, 8)
    timing = runs((1, 2), (3, 4)) + composition((3, 1), (1, -2), version=1) + sync(1, 3)
    check(exe, folder / "mixed-runs", media + header(stream(layout + timing)), [
        (23, 0, 1, 2, 1, 14, 1), (23, 2, 3, 4, 0, 15, 3),
        (23, 6, 7, 4, 1, 18, 2), (23, 10, 8, 4, 0, 8, 4),
    ])
    case("late-index-error", 3, steady, "Index(OutsideMedia)", start=18)
    print(f"{tested + 2} packet timing cases passed.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        synthetic(binary, Path(tmp))
    if len(sys.argv) > 2:
        from reference import generated
        generated(binary)
