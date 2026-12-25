"""Compare every aligned subrectangle with source samples selected in luma space."""
from pathlib import Path
import random
import subprocess
import sys
import tempfile


def check(binary, root, w, h, pads, rng):
    strides = []
    planes = []
    for name, sub, pad in zip(("y", "cb", "cr"), (1, 2, 2), pads):
        cols, rows = len(range(0, w, sub)), len(range(0, h, sub))
        strides.append(cols + pad)
        data = [rng.randbytes(cols) for _ in range(rows)]
        planes.append((sub, data))
        (root / name).write_bytes(b"".join(row + bytes([255]) * pad for row in data))

    expected = bytearray()
    count = 0
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            for bottom in range(y + 1, h + 1):
                for right in range(x + 1, w + 1):
                    for sub, data in planes:
                        expected.extend(data[j // sub][i // sub]
                                        for j in range(y, bottom, sub)
                                        for i in range(x, right, sub))
                    count += 1
    cmd = [binary, root, *map(str, (w, h, *strides))]
    actual = subprocess.check_output(cmd, timeout=10)
    if actual != expected:
        raise AssertionError((w, h, strides, len(actual), len(expected)))
    return count


def main(binary):
    subprocess.run([binary], check=True, timeout=10)
    rng = random.Random(76)
    with tempfile.TemporaryDirectory() as root:
        n = sum(check(binary, Path(root), w, h, pads, rng)
                for w, h in [(1, 1), (1, 8), (9, 1), (2, 2), (5, 3), (8, 9), (13, 10), (16, 12)]
                for pads in [(0, 0, 0), (7, 1, 5)])
    print(f"All three planes matched the scalar reference on {n} crops.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
