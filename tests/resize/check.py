"""Compare all Y, Cb, Cr output bytes with an independent fixed-point model."""
from fractions import Fraction
from math import floor
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile


def axis(source, target):
    # Quantize whole coordinates, then split them into two neighbors.
    for i in range(target):
        center = (Fraction(i) + Fraction(1, 2)) * source / target - Fraction(1, 2)
        q = floor(center * 4096 + Fraction(1, 2))
        left, right_weight = divmod(q, 4096)
        yield [(max(0, min(source - 1, x)), weight)
               for x, weight in ((left, 4096 - right_weight), (left + 1, right_weight))]


def reference(pixels, w, h, dw, dh):
    # Evaluate a single four-tap dot product rather than two 1D passes.
    cols = list(axis(w, dw))
    for rows in axis(h, dh):
        for col in cols:
            total = sum(pixels[y*w+x] * wx * wy for y, wy in rows for x, wx in col)
            yield (total + 4096**2 // 2) // 4096**2


def ffmpeg(pixels, w, h, dw, dh):
    # Resize each plane directly. This avoids chroma resiting and range changes.
    return subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "gray",
        "-s", f"{w}x{h}", "-i", "-", "-vf",
        f"scale={dw}:{dh}:flags=bilinear+accurate_rnd+bitexact:in_range=full:out_range=full",
        "-frames:v", "1", "-threads", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-",
    ], input=pixels, timeout=15)


def pillow(pixels, w, h, dw, dh):
    from PIL import Image
    image = Image.frombytes("L", (w, h), pixels)
    return image.transform((dw, dh), Image.Transform.AFFINE, (w/dw, 0, 0, 0, h/dh, 0),
                           resample=Image.Resampling.BILINEAR).tobytes()


def cases(rng):
    # Legacy half-scale case, identity, down-to-one, ties, independent axes,
    # border replication, Q12 phase carry, and the largest permitted axes.
    yield from [(6, 4, 3, 2), (9, 7, 9, 7), (12, 8, 1, 1), (2, 2, 1, 1),
                (1, 7, 13, 1), (8, 1, 1, 9), (1, 1, 5, 7),
                (2, 1, 8193, 1), (32768, 1, 32768, 1), (1, 32768, 1, 7)]
    for i in range(100):
        yield tuple(rng.randint(1, 29) for _ in range(4))


def exercise(binary, path, rng, dims, padded, pattern=None):
    w, h, dw, dh = dims
    x, y, right, bottom = (2, 4, 3, 1) if padded else (0, 0, 0, 0)
    width, height = x + w + right, y + h + bottom
    strides = []
    storage = bytearray()
    planes = []
    for plane, step in enumerate((1, 2, 2)):
        sw, sh, cw, ch, tw, th = ((n + step - 1) // step for n in
                                  (width, height, w, h, dw, dh))
        stride = sw + ([1, 9, 6][plane] if padded else 0)
        strides.append(stride)
        data = bytearray([255 - 31 * plane]) * (stride * sh)
        pixels = rng.randbytes(cw * ch) if pattern is None else bytes(
            pattern(i, plane) for i in range(cw * ch))
        for j in range(ch):
            start = (y // step + j) * stride + x // step
            data[start:start+cw] = pixels[j*cw:(j+1)*cw]
        storage.extend(data)
        planes.append((pixels, cw, ch, tw, th))
    path.write_bytes(storage)
    args = [width, height, *strides, x, y, w, h, dw, dh]
    got = subprocess.check_output([binary, path, *map(str, args)], timeout=10)
    for plane, source in enumerate(planes):
        expected = bytes(reference(*source))
        part, got = got[:len(expected)], got[len(expected):]
        if part != expected:
            raise AssertionError((args, plane, "Q12 mismatch"))
        yield plane, source, part
    if got:
        raise AssertionError("extra output")


def run(binary, external, affine):
    subprocess.run([binary], check=True, timeout=10)
    rng = random.Random(77)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "source.yuv"
        count = 0
        for dims in cases(rng):
            for padded in (False, True):
                count += len(list(exercise(binary, path, rng, dims, padded)))
        for pattern in (lambda i, p: 255, lambda i, p: 0, lambda i, p: 255 * ((i+p) % 2)):
            count += len(list(exercise(binary, path, rng, (18, 8, 9, 4), True, pattern)))
        print(f"All {count} resized planes matched the Q12 reference byte for byte.")
        for scaler, enabled, sizes in [
            (ffmpeg, external, [(32, 18, 48, 36), (35, 21, 63, 37)]),
            (pillow, affine, [(32, 18, 48, 36), (35, 21, 63, 37),
                              (59, 39, 20, 13), (32, 18, 13, 27)]),
        ]:
            if not enabled:
                continue
            peak = [0, 0, 0]
            for dims in sizes:
                for plane, source, got in exercise(binary, path, random.Random(77), dims, True):
                    other = scaler(*source)
                    if len(other) != len(got):
                        raise AssertionError((dims, plane, "length"))
                    delta = max(abs(a-b) for a, b in zip(other, got))
                    peak[plane] = max(peak[plane], delta)
            print(f"{scaler.__name__} peak absolute error [Y, Cb, Cr]: {peak}")
            if max(peak) > 1:
                raise AssertionError(peak)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), len(sys.argv) > 2, os.getenv("RATTLE_RESIZE_PILLOW") == "1")
