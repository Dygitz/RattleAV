"""Check the scalar and SIMD paths against a separate integer reference."""
from pathlib import Path
import random
import subprocess
import sys
import tempfile


def reference(data, width, height, stride):
    # Average just the in-bounds pixels. On a 2x2 tile this is equivalent
    # to duplicating the final column, row or both before rounding.
    out = bytearray()
    for y in range(0, height, 2):
        for x in range(0, width, 2):
            area = [data[j * stride + i] for j in range(y, min(y + 2, height))
                    for i in range(x, min(x + 2, width))]
            out.append((sum(area) + len(area) // 2) // len(area))
    return bytes(out)


def cases():
    rng = random.Random(25)
    for width in range(1, 100):
        for height in (1, 2, 3 + width % 4):
            pixels = rng.randbytes(width * height)
            for pad in (0, 13):
                # Padding alternates between extreme values without changing live pixels.
                data = b"".join(pixels[y * width:(y + 1) * width] + bytes([255 * (y % 2)]) * pad
                                for y in range(height))
                yield width, height, width + pad, data

    # All sums 0..1020, including every half-way case. Using different
    # distributions detects double rounding via repeated byte averages.
    for order in [(0, 1, 2, 3), (2, 0, 3, 1)]:
        tiles = [bytes(min(max(n - 255 * i, 0), 255) for i in order) for n in range(1021)]
        row = 2 * len(tiles)
        yield row, 2, row, b"".join(t[:2] for t in tiles) + b"".join(t[2:] for t in tiles)
    for value in (0, 255):
        yield 193, 17, 200, bytes([value]) * 3400


def run(binary):
    # No arguments runs direct API checks for short buffers and format errors.
    subprocess.run([binary], check=True, timeout=10)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "plane"
        count = 0
        for width, height, stride, data in cases():
            path.write_bytes(data)
            command = [binary, path, str(width), str(height), str(stride), "2"]
            result = subprocess.run(command, capture_output=True, timeout=10)
            if result.returncode or result.stdout != reference(data, width, height, stride):
                raise AssertionError((width, height, stride, result.returncode, result.stderr))
            count += 1
    print(f"Both scaler paths matched the integer reference on {count} planes.")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
