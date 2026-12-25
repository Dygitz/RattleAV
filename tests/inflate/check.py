"""Compare bounded DEFLATE with Python zlib using deterministic binary inputs."""
import random
import struct
from pathlib import Path
import subprocess
import sys
import tempfile
import zlib


def encode(data, strategy=zlib.Z_DEFAULT_STRATEGY, level=6, window=15):
    c = zlib.compressobj(level, zlib.DEFLATED, window, 8, strategy)
    return c.compress(data) + c.flush()


def singleton():
    # Dynamic tree with one end-of-block symbol and no distance symbols.
    # Width symbols 0, 1 and 18 use Huffman codes 10, 11 and 0 respectively.
    fields = [(5, 3), (0, 5), (0, 5), (14, 4)]
    fields += [(w, 3) for w in [0, 0, 1, 2] + [0] * 13 + [2]]
    # 138 + 118 unused literal codes, one-bit terminator, unused distance.
    fields += [(0, 1), (127, 7), (0, 1), (107, 7), (3, 2), (1, 2), (0, 1)]
    pos = packed = 0
    for value, width in fields:
        packed |= value << pos
        pos += width
    return b"\x78\x01" + packed.to_bytes((pos + 7) // 8, "little") + b"\x00\x00\x00\x01"


def run(binary, path):
    passed = 0

    def check(blob, original, *, error=None, size=None):
        nonlocal passed
        path.write_bytes(struct.pack(">I", len(original) if size is None else size) + blob)
        result = subprocess.run([binary, path], capture_output=True, timeout=10)
        if error:
            valid = (result.returncode, result.stdout, result.stderr) == (1, b"", error + b"\n")
        else:
            valid = (result.returncode, result.stdout, result.stderr) == (0, original, b"")
        if not valid:
            raise AssertionError((len(blob), blob[:20].hex(), len(original), error, result.returncode,
                                  result.stderr, result.stdout[:20]))
        passed += 1

    rng = random.Random(1951)
    pattern = b"abracadabra" * 1200
    inputs = [b"", b"A", bytes(range(256)) * 9, bytes(131075), pattern,
              rng.randbytes(131077), bytes(rng.randrange(7) for _ in range(12345))]
    kinds = set()
    for data in inputs:
        for strategy in (zlib.Z_DEFAULT_STRATEGY, zlib.Z_FILTERED, zlib.Z_RLE, zlib.Z_FIXED,
                         zlib.Z_HUFFMAN_ONLY):
            for level in (0, 1, 6, 9):
                encoded = encode(data, strategy, level)
                kinds.add((encoded[2] >> 1) & 3)
                check(encoded, data)
    if kinds != {0, 1, 2}:
        raise AssertionError(f"missing block types {kinds}")
    for window in range(9, 16):
        check(encode(pattern, window=window), pattern)

    # Force a non-final block and retain the dictionary for the next block.
    a = rng.randbytes(30000)
    c = zlib.compressobj()
    encoded = c.compress(a) + c.flush(zlib.Z_SYNC_FLUSH) + c.compress(a) + c.flush()
    check(encoded, a + a)

    check(singleton(), zlib.decompress(singleton()))
    data = encode(pattern)
    check(data[:-1] + bytes([data[-1] ^ 1]), pattern, error=b"Checksum")
    check(data, pattern, size=len(pattern) + 1, error=b"Size")
    check(data, pattern, size=len(pattern) - 1, error=b"Size")
    for bad in (b"", b"x", data[:1] + b"\x00" + data[2:], data[:-4] + b"x" + data[-4:],
                data + data, data[0:2] + b"\x07" + data[-4:], data[:2] + b"\x01\x00\x00\x00\x00" + data[-4:],
                data[:2] + b"\x05\x00\x00\x00" + data[-4:]):
        check(bad, pattern, error=b"Invalid")
    print(f"Compared {passed} zlib cases.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp) / "input")
