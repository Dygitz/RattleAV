"""Encode scan-ordered residuals, verify decoded levels and exact bit boundaries."""

from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile


# Codewords indexed by the symbols being written. This encoder uses the
# H.264 values in Tables 9-5 and 9-7 to 9-10, independently of the decoder's
# prefix lookup. Token rows are indexed by TotalCoeff, columns by TrailingOnes.
TOKENS = [
    """
    1 - - -
    000101 01 - -
    00000111 000100 001 -
    000000111 00000110 0000101 00011
    0000000111 000000110 00000101 000011
    00000000111 0000000110 000000101 0000100
    0000000001111 00000000110 0000000101 00000100
    0000000001011 0000000001110 00000000101 000000100
    0000000001000 0000000001010 0000000001101 0000000100
    00000000001111 00000000001110 0000000001001 00000000100
    00000000001011 00000000001010 00000000001101 0000000001100
    000000000001111 000000000001110 00000000001001 00000000001100
    000000000001011 000000000001010 000000000001101 00000000001000
    0000000000001111 000000000000001 000000000001001 000000000001100
    0000000000001011 0000000000001110 0000000000001101 000000000001000
    0000000000000111 0000000000001010 0000000000001001 0000000000001100
    0000000000000100 0000000000000110 0000000000000101 0000000000001000
    """.split(),
    """
    11 - - -
    001011 10 - -
    000111 00111 011 -
    0000111 001010 001001 0101
    00000111 000110 000101 0100
    00000100 0000110 0000101 00110
    000000111 00000110 00000101 001000
    00000001111 000000110 000000101 000100
    00000001011 00000001110 00000001101 0000100
    000000001111 00000001010 00000001001 000000100
    000000001011 000000001110 000000001101 00000001100
    000000001000 000000001010 000000001001 00000001000
    0000000001111 0000000001110 0000000001101 000000001100
    0000000001011 0000000001010 0000000001001 0000000001100
    0000000000111 00000000001011 0000000000110 0000000001000
    00000000001001 00000000001000 00000000001010 0000000000001
    00000000000111 00000000000110 00000000000101 00000000000100
    """.split(),
    """
    1111 - - -
    001111 1110 - -
    001011 01111 1101 -
    001000 01100 01110 1100
    0001111 01010 01011 1011
    0001011 01000 01001 1010
    0001001 001110 001101 1001
    0001000 001010 001001 1000
    00001111 0001110 0001101 01101
    00001011 00001110 0001010 001100
    000001111 00001010 00001101 0001100
    000001011 000001110 00001001 00001100
    000001000 000001010 000001101 00001000
    0000001101 000000111 000001001 000001100
    0000001001 0000001100 0000001011 0000001010
    0000000101 0000001000 0000000111 0000000110
    0000000001 0000000100 0000000011 0000000010
    """.split(),
    """
    01 - - -
    000111 1 - -
    000100 000110 001 -
    000011 0000011 0000010 000101
    000010 00000011 00000010 0000000
    """.split(),
]
ZEROS = [
    "1 011 010 0011 0010 00011 00010 000011 000010 0000011 0000010 00000011 00000010 000000011 000000010 000000001".split(),
    "111 110 101 100 011 0101 0100 0011 0010 00011 00010 000011 000010 000001 000000".split(),
    "0101 111 110 101 0100 0011 100 011 0010 00011 00010 000001 00001 000000".split(),
    "00011 111 0101 0100 110 101 100 0011 011 0010 00010 00001 00000".split(),
    "0101 0100 0011 111 110 101 100 011 0010 00001 0001 00000".split(),
    "000001 00001 111 110 101 100 011 010 0001 001 000000".split(),
    "000001 00001 101 100 011 11 010 0001 001 000000".split(),
    "000001 0001 00001 011 11 10 010 001 000000".split(),
    "000001 000000 0001 11 10 001 01 00001".split(),
    "00001 00000 001 11 10 01 0001".split(),
    "0000 0001 001 010 1 011".split(),
    "0000 0001 01 1 001".split(),
    "000 001 1 01".split(),
    "00 01 1".split(),
    "0 1".split(),
]
CHROMA = [
    "1 01 001 000".split(),
    "1 01 00".split(),
    "1 0".split(),
]
RUN = [
    "1 0".split(),
    "1 01 00".split(),
    "11 10 01 00".split(),
    "11 10 01 001 000".split(),
    "11 10 011 010 001 000".split(),
    "11 000 001 011 010 101 100".split(),
    "111 110 101 100 011 010 001 0001 00001 000001 0000001 00000001 000000001 0000000001 00000000001".split(),
]


def token(n, ones, size, nc):
    if size == 4:
        return TOKENS[3][4 * n + ones]
    if nc >= 8:
        return f"{4 * (n - 1) + ones if n else 3:06b}"
    return TOKENS[0 if nc < 2 else 1 if nc < 4 else 2][4 * n + ones]


def encode_level(value, suffix, first):
    """Partition the positive code space into ordinary and escape ranges."""
    code = 2 * (abs(value) - 1 - first) + int(value < 0)
    assert code >= 0
    if suffix == 0 and 14 <= code < 30:
        return "0" * 14 + "1" + f"{code - 14:04b}"
    if code < (15 << suffix):
        return "0" * (code >> suffix) + "1" + (f"{code % (1 << suffix):0{suffix}b}" if suffix else "")
    tail = code - (15 << max(1, suffix))
    width = 12
    while tail >= (1 << width):
        tail -= 1 << width
        width += 1
    return "0" * (width + 3) + "1" + f"{tail:0{width}b}"


def encode(scan, nc):
    size = len(scan)
    positions = [i for i in reversed(range(size)) if scan[i]]
    levels = [scan[i] for i in positions]
    n = len(levels)
    ones = 0
    while ones < min(n, 3) and abs(levels[ones]) == 1:
        ones += 1
    bits = token(n, ones, size, nc)
    if not n:
        return bits
    bits += "".join("1" if x < 0 else "0" for x in levels[:ones])
    suffix = int(n > 10 and ones < 3)
    for i in range(ones, n):
        bits += encode_level(levels[i], suffix, i == ones and ones < 3)
        suffix = max(1, suffix)
        if suffix < 6 and abs(levels[i]) > (3 << (suffix - 1)):
            suffix += 1
    zeros = positions[0] + 1 - n
    if n < size:
        bits += (CHROMA if size == 4 else ZEROS)[n - 1][zeros]
    for a, b in zip(positions, positions[1:]):
        if zeros == 0:
            break
        run = a - b - 1
        bits += RUN[min(zeros, 7) - 1][run]
        zeros -= run
    return bits


def table_vectors():
    # Every valid coeff_token, including classes with no trailing ones.
    for size in (4, 15, 16):
        for nc in ([0] if size == 4 else [0, 2, 4, 8]):
            for count in range(size + 1):
                for ones in range(min(count, 3) + 1):
                    tail = [-1, 1, -1][:ones]
                    yield [-2] * (count - ones) + tail + [0] * (size - count), nc

    # Every total_zeros and run_before code. Include gaps reaching index 15.
    for size in (4, 15, 16):
        for count in range(1, size):
            for zeros in range(size - count + 1):
                yield [0] * zeros + [1] * count + [0] * (size - count - zeros), 0
    for zeros in range(1, 15):
        for run in range(zeros + 1):
            yield [0] * (zeros - run) + [-1] + [0] * run + [1] + [0] * (14 - zeros), 16


def vectors():
    yield from table_vectors()
    # Escape boundaries and suffix length growth at each threshold.
    for magnitude in (2, 3, 8, 9, 16, 17, 2064):
        for sign in (-1, 1):
            yield [sign * magnitude, 0, 0, 0], 0
    for x in (-2528, 2528):
        yield [x, 49, 25, 13, 7, 4] + [0] * 10, 0
    yield list(reversed([3, 4, -6, 7, 12, 13, -24, 25, 48, -49, 96, -97, 1, 128, -1, 999])), 1
    rng = random.Random(68)
    for _ in range(200):
        size = rng.choice([4, 15, 16])
        scan = [rng.choice([0, 0, 0, 1, -1, rng.randint(-2048, 2048)]) for _ in range(size)]
        yield scan, 0 if size == 4 else rng.randrange(17)


def reject():
    # Cut at every bit of a block containing signs, escapes, zeros and runs.
    scan = [0, 2064, 0, -4, 0, 1, 0, -1] + [0] * 8
    for size, nc, bits in ((16, 0, encode(scan, 0)), (4, 0, encode([2, 0, -1, 0], 0))):
        for i in range(len(bits)):
            yield size, nc, bits[:i], 4
    yield 16, 8, "000010", 4  # one coefficient with two trailing signs
    yield 16, 8, "000111", 4
    yield 16, 0, "0" * 16, 4
    yield 15, 8, token(16, 3, 16, 8), 4
    yield 15, 0, encode([0] * 15 + [1], 0), 4
    yield 16, 0, token(2, 2, 16, 0) + "01" + ZEROS[1][7] + RUN[6][8], 4
    yield 16, 0, token(1, 0, 16, 0) + "0" * 20, 5
    for x in (2065, -2065, 32768, -32768):
        yield 4, 0, encode([0, 0, 0, x], 0), 5
    for x in (-2529, 2529):
        yield 16, 0, encode([x, 49, 25, 13, 7, 4] + [0] * 10, 0), 5
    for size, nc in ((4, 1), (0, 0), (16, 17), (8, 0), (17, 1)):
        yield size, nc, "1", 5


def run(exe, path, size, nc, bits, expected, payload=b"", trim=0):
    # Right-align the code so truncation tests cannot consume padding.
    pos = -len(bits) % 8
    raw = int("0" + "1" * pos + bits, 2).to_bytes((pos + len(bits)) // 8, "big")
    end = pos + len(bits) - trim
    path.write_bytes(struct.pack(">BBBH", size, nc, pos, end) + raw + payload)
    p = subprocess.run([exe, path], capture_output=True, timeout=15)
    assert p.returncode == expected and not p.stderr, (size, nc, bits, p)
    if expected:
        assert not p.stdout
        return
    count, end, *levels = struct.unpack(">BI16i", p.stdout)
    assert end == len(bits) + pos, (size, nc, bits, end)
    return count, levels


def check(exe):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "block"
        for i, (scan, nc) in enumerate(vectors(), 1):
            bits = encode(scan, nc)
            count, actual = run(exe, path, len(scan), nc, bits, 0, b"\xad")
            expected = [0] * (len(scan) == 15) + scan + [0] * (12 if len(scan) == 4 else 0)
            assert count == sum(x != 0 for x in scan) and actual == expected, (nc, bits, scan, actual)
        for j, case in enumerate(reject(), 1):
            run(exe, path, *case)
        # All bytes are available, but the final bit is outside the slice.
        exact = encode([1, 0, -2, 0], 0)
        for trim in (1, len(exact), -1):
            run(exe, path, 4, 0, exact, 4, trim=trim)
            j += 1
    print(f"CAVLC matched {i} encoded blocks and rejected {j} invalid or unsupported inputs.")


if __name__ == "__main__":
    check(sys.argv[1])
