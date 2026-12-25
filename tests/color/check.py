"""Compare both directions to independent normalized rational color equations."""
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import random
import subprocess
import sys
import tempfile


def quantize(value):
    return min(255, max(0, (value + F(1, 2)) // 1))


def reference(w, h, planes, mode):
    kr, kb = (F("0.2126"), F("0.0722")) if mode & 1 else (F("0.299"), F("0.114"))
    kg = 1 - kr - kb
    black, y_span, c_span = (0, 255, 255) if mode & 2 else (16, 219, 224)
    if not mode & 8:
        y, cb, cr = planes
        rgb = bytearray()
        for i, sample in enumerate(y):
            row, col = divmod(i, w)
            k = (row // 2) * ((w+1)//2) + col // 2
            level = F(sample - black, y_span)
            r = level + 2 * (1 - kr) * F(cr[k] - 128, c_span)
            b = level + 2 * (1 - kb) * F(cb[k] - 128, c_span)
            g = (level - kr * r - kb * b) / kg
            rgb.extend(quantize(255 * v) for v in (r, g, b))
        return [bytes(rgb)]

    # Convert every pixel at full resolution before sampling the color planes.
    y = bytearray()
    full = []
    rgb, = planes
    for r, g, b in zip(rgb[::3], rgb[1::3], rgb[2::3]):
        level = (kr * r + kg * g + kb * b) / 255
        y.append(quantize(black + y_span * level))
        full.append(((F(b, 255) - level) / (2 * (1 - kb)),
                     (F(r, 255) - level) / (2 * (1 - kr))))
    cb, cr = bytearray(), bytearray()
    for j in range(0, h, 2):
        for i in range(0, w, 2):
            cols = 1 if mode & 4 else 2
            cells = [full[row*w + col] for row in range(j, min(j+2, h))
                     for col in range(i, min(i+cols, w))]
            for out, channel in zip((cb, cr), zip(*cells)):
                out.append(quantize(128 + c_span * sum(channel) / len(cells)))
    return [bytes(y), bytes(cb), bytes(cr)]


def padded(w, planes, pad, fill):
    widths = [3*w] if len(planes) == 1 else [w, (w+1)//2, (w+1)//2]
    return b"".join(data[i:i+width] + bytes([fill]) * (pad * k)
                    for k, (data, width) in enumerate(zip(planes, widths), 1)
                    for i in range(0, len(data), width))


def cases(encode):
    if encode:
        # White, yellow, cyan, green, magenta, red, blue, black.
        # Order product by G, R, B to put the bars in descending luma order.
        bars = b"".join(bytes((r, g, b)) * 2 for g, r, b in product((255, 0), repeat=3))
        yield 16, 2, [bars * 2]
        yield 256, 1, [bytes(i for i in range(256) for _ in range(3))]
        yield 2, 2, [bytes([255, 0, 0, 0, 0, 255]) * 2]
        endpoints = (0, 1, 16, 127, 128, 235, 240, 254, 255)
        row = b"".join(bytes(p) * 2 for p in product(endpoints, repeat=3))
        yield len(row)//3, 2, [row * 2]
    else:
        # Encoded BT.601 limited-range bars, also interpreted with the other tags.
        bars = bytes([235, 210, 170, 145, 106, 81, 41, 16])
        yield 16, 2, [bytes(v for v in bars for _ in range(2)) * 2,
                      bytes([128, 16, 166, 54, 202, 90, 240, 128]),
                      bytes([128, 146, 16, 34, 222, 240, 110, 128])]
        yield 256, 1, [bytes(range(256)), bytes([128])*128, bytes([128])*128]
        levels = bytes([0, 1, 15, 16, 17, 127, 128, 234, 235, 236, 254, 255])
        edges = (0, 1, 15, 16, 17, 127, 128, 129, 239, 240, 241, 254, 255)
        pairs = list(product(edges, repeat=2))
        yield len(levels), 2*len(pairs), [
            levels * (2*len(pairs)),
            *(bytes(v for v in col for _ in range(len(levels)//2)) for col in zip(*pairs))]
    rng = random.Random(78)
    for w, h in [(1, 1), (1, 7), (7, 1), (2, 3), (3, 2), (9, 5), (16, 16), (33, 18)]:
        c = ((w+1)//2) * ((h+1)//2)
        yield w, h, [rng.randbytes(n) for n in ([3*w*h] if encode else [w*h, c, c])]


def run(binary):
    subprocess.run([binary], check=True, timeout=10)
    count = 0
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "input"
        for mode in range(16):
            for w, h, source in cases(mode & 8):
                target = reference(w, h, source, mode)
                for pad in (0, 5):
                    path.write_bytes(padded(w, source, pad, 0xF3))
                    cmd = [binary, path, str(w), str(h), str(pad), str(mode)]
                    result = subprocess.run(cmd, check=True, stdout=subprocess.PIPE, timeout=10)
                    expected = padded(w, target, pad, 0xCD)
                    if result.stdout != expected:
                        k = next((i for i, (v, t) in enumerate(zip(result.stdout, expected)) if v != t),
                                 min(len(result.stdout), len(expected)))
                        raise AssertionError((mode, w, h, pad, k, result.stdout[k:k+3], expected[k:k+3]))
                    count += 1
    print(f"RGB and YUV420 matched the exact rational reference on {count} frames, maximum error 0.")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
