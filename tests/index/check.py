"""Check complete sample sequences, table errors and media boundaries."""
import sys
import tempfile
from pathlib import Path

from cases import box, check, constant, header, mapping, offsets, sizes, stream, table
from sample_cases import extended


def synthetic(exe, folder):
    data = box(b"mdat", bytes(16))
    one = mapping((1, 1, 1))
    fixed = constant(4, 1)
    pos = offsets(8)
    valid = one + fixed + pos
    maximum = 2**32 - 1
    tests = [
        ("single", valid, [(23, 8, 4)]),
        ("constant", mapping((1, 2, 1)) + constant(4, 4) + offsets(8, 16),
         [(23, 8, 4), (23, 12, 4), (23, 16, 4), (23, 20, 4)]),
        ("run-change", offsets(8, 14, 20, wide=True) + sizes(1, 5, 3, 2, 4) +
         mapping((1, 2, 1), (3, 1, 1)),
         [(23, 8, 1), (23, 9, 5), (23, 14, 3), (23, 17, 2), (23, 20, 4)]),
        ("physical-order", one + sizes(2, 4) + offsets(21, 8), [(23, 21, 2), (23, 8, 4)]),
        ("empty", mapping() + sizes() + offsets(), []),
        ("no-sizes", one + pos, "Malformed"),
        ("no-map", fixed + pos, "Malformed"),
        ("no-offsets", one + fixed, "Malformed"),
        ("duplicate-sizes", valid + fixed, "Malformed"),
        ("duplicate-map", valid + one, "Malformed"),
        ("duplicate-offsets", valid + pos, "Malformed"),
        ("both-offsets", valid + offsets(8, wide=True), "Malformed"),
        ("compact", one + pos + box(b"stz2", bytes(12)), "Unsupported"),
        ("both-sizes", valid + box(b"stz2", bytes(12)), "Unsupported"),
        ("zero-description", mapping((1, 1, 0)) + fixed + pos, "Malformed"),
        ("changed-description", mapping((1, 1, 1), (2, 1, 2)) + offsets(8, 12) +
         sizes(4, 4), "Unsupported"),
        ("zero-chunk", mapping((0, 1, 1)) + fixed + pos, "Malformed"),
        ("late-start", mapping((2, 1, 1)) + fixed + pos, "Malformed"),
        ("past-last", mapping((1, 1, 1), (2, 1, 1)) + fixed + pos, "Malformed"),
        ("duplicate-run", mapping((1, 1, 1), (1, 1, 1)) + fixed + pos, "Malformed"),
        ("decreasing", mapping((1, 1, 1), (3, 1, 1), (2, 1, 1)) + sizes(1, 1, 1) +
         offsets(8, 9, 10), "Malformed"),
        ("empty-run", mapping((1, 0, 1)) + fixed + pos, "Malformed"),
        ("zero-size", one + sizes(0) + pos, "Unsupported"),
        ("empty-map", mapping() + pos + fixed, "CountMismatch"),
        ("empty-offsets", one + offsets() + fixed, "CountMismatch"),
        ("missing-sample", mapping((1, 2, 1)) + pos + sizes(1), "CountMismatch"),
        ("extra-sample", one + pos + sizes(1, 2), "CountMismatch"),
        ("large-product", mapping((1, maximum, 1)) + offsets(8, 12) +
         constant(1, maximum - 1), "CountMismatch"),
        ("huge-row-count", table(b"stsc", b"", maximum) + fixed + pos, "Malformed"),
        ("short-stsz", constant(0, 1) + one + pos, "Malformed"),
        ("fixed-trailer", box(b"stsz", fixed[8:] + bytes(4)) + one + pos, "Malformed"),
        ("short-co64", table(b"co64", bytes(7)) + one + fixed, "Malformed"),
        ("extra-offset", table(b"stco", bytes(8)) + one + fixed, "Malformed"),
        ("short-run", table(b"stsc", bytes(11)) + pos + fixed, "Malformed"),
        ("future-version", table(b"stco", bytes(4), full=1 << 24) + one + fixed, "Unsupported"),
        ("in-header", one + fixed + offsets(7), "OutsideMedia"),
        ("at-end", one + fixed + offsets(24), "OutsideMedia"),
        ("cross-end", one + fixed + offsets(21), "OutsideMedia"),
        ("late-crossing", mapping((1, 2, 1)) + sizes(16, 1) + pos, "OutsideMedia"),
        ("past-file", one + fixed + offsets(maximum), "OutsideMedia"),
        ("unsigned-limit", one + fixed + offsets(2**64 - 1, wide=True), "Overflow"),
    ]
    for name, tables, result in tests:
        check(exe, folder / name, data + header(stream(tables)), result)

    audio = mapping((1, 2, 1)) + constant(2, 4) + offsets(8, 16)
    video = one + sizes(4, 4) + offsets(12, 20)
    check(exe, folder / "interleaved", data + header(stream(audio, 91, audio=True), stream(video)),
          [(91, 8, 2), (91, 10, 2), (91, 16, 2), (91, 18, 2), (23, 12, 4), (23, 20, 4)])
    # No sample may occupy the skipped box or bridge distinct media payloads.
    split = data + box(b"free", bytes(8)) + extended(b"mdat", bytes(4))
    for name, positions, result in [
        ("two-bodies", [20, 56], [(23, 20, 4), (23, 56, 4)]),
        ("gap", [32], "OutsideMedia"),
        ("extended-header", [52], "OutsideMedia"),
        ("straddle", [22], "OutsideMedia"),
    ]:
        tables = one + constant(4, len(positions)) + offsets(*positions)
        check(exe, folder / name, split + header(stream(tables)), result)

    start = len(header(stream(valid))) + 8
    end = header(stream(one + fixed + offsets(start))) + bytes(4) + b"mdat" + b"last"
    check(exe, folder / "to-eof", end, [(23, start, 4)])
    print(f"{len(tests) + 6} sample index cases passed.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        synthetic(binary, Path(tmp))
    if len(sys.argv) > 2:
        from reference import compare
        compare(binary, Path(sys.argv[2]))
