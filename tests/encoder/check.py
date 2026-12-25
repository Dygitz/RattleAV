"""Cross-check macroblock choices, serialized bytes and decoded Y, Cb, Cr."""
from pathlib import Path
import random
import subprocess
import sys
import tempfile

import directional
from frames import corpus
from syntax import frame


def mean(edge):
    return (sum(edge) + len(edge) // 2) // len(edge) if edge else 128


def reference(data, w, h, adaptive):
    # Index the original samples directly. Reconstruct into a separate image
    # so an incorrect read of a future pixel cannot pick up a source sample.
    out = bytearray(len(data))
    blocks = []
    for row in range(h // 16):
        for col in range(w // 16):
            block = []
            pixels = []
            for side, offset in [(16, 0), (8, w * h), (8, w * h * 5 // 4)]:
                stride = w * side // 16
                start = offset + side * (row * stride + col)
                indices = [start + j * stride + i for j in range(side) for i in range(side)]
                block.extend(indices)
                top = out[start - stride:start - stride + side] if row else bytearray()
                left = bytearray(out[start - 1 + j * stride] for j in range(side)) if col else bytearray()
                if side == 16:
                    dc = mean(top + left)
                    # Exhaustively minimize squared error over the three
                    # reconstructions. The encoder uses a DC sum instead.
                    choice = {0: dc, 1: min(dc + 10, 255), -1: max(dc - 10, 0)}
                    coeff = min(choice, key=lambda c: sum((data[k] - choice[c]) ** 2 for k in indices))
                    pixels += [choice[coeff]] * 256
                else:
                    a = mean(top[:4] + left[:4])
                    b = mean(top[4:] or left[:4])
                    c = mean(left[4:] or top[:4])
                    d = mean(top[4:] + left[4:])
                    pixels += ([a] * 4 + [b] * 4) * 4 + ([c] * 4 + [d] * 4) * 4
            raw = bytes(data[k] for k in block)
            if adaptive and max(abs(x - y) for x, y in zip(raw, pixels)) <= 8:
                blocks.append((2, 0, coeff))
            else:
                blocks.append(raw)
                pixels = raw
            for k, v in zip(block, pixels):
                out[k] = v
    return frame(w // 16, h // 16, blocks), bytes(out)


def cases():
    yield from corpus()
    yield from directional.stripes()
    # Both ties and one-unit perturbations of the residual sum.
    for base in (123, 133):
        for delta in (-1, 0, 1):
            yield f"tie-{base}-{delta}", 16, 16, bytes([base + delta]) + bytes([base]) * 255 + bytes([128]) * 128
    for value in (109, 110, 146, 147):
        yield f"limit-{value}", 16, 16, bytes([value]) * 256 + bytes([128]) * 128
    for value in (119, 120, 136, 137):
        yield f"chroma-{value}", 16, 16, bytes([128]) * 383 + bytes([value])
    for p, q in ((3, 0), (251, 255)):
        yield f"clip-{p}", 32, 16, (bytes([p]) * 16 + bytes([q]) * 16) * 16 + bytes([128]) * 256
    yield "escaped", 128, 128, bytes(24576)
    yield "start-codes", 16, 16, bytes.fromhex("000000000001000002000003") * 32
    rng = random.Random(31)
    for w, h in [(16, 128), (128, 16), (32, 48), (64, 80), (112, 96)]:
        data = bytes(rng.randrange(123, 134) for _ in range(w * h * 3 // 2))
        yield f"planar-{w}", w, h, data


def decode(encoded):
    return subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-c:v", "h264", "-f", "h264", "-i", "-", "-pix_fmt", "yuv420p",
        "-frames:v", "1", "-threads", "1", "-f", "rawvideo", "-",
    ], input=encoded, timeout=15)


def run(exe, root, local):
    source = root / "raw.yuv"
    path = root / "out.h264"
    count = 0
    for name, w, h, data in cases():
        source.write_bytes(data)
        for mode in ("pcm", "adaptive"):
            cmd = [exe, source, str(w), str(h), mode, "2"]
            stream = subprocess.check_output(cmd, timeout=10)
            expected, reconstruction = reference(data, w, h, mode == "adaptive")
            if stream != expected:
                raise AssertionError((name, mode, "bitstream differs from reference"))
            path.write_bytes(stream)
            actual = subprocess.check_output([exe, "--decode", path], timeout=10)
            if actual != reconstruction or (local and actual != decode(stream)):
                raise AssertionError((name, mode, "YUV reconstruction differs"))
            if mode == "pcm" and actual != data:
                raise AssertionError((name, mode, "lossless mismatch"))
            if max(abs(a - b) for a, b in zip(data, actual)) > 8:
                raise AssertionError((name, mode, "sample error"))
            count += 1
        for mode, cap in (("stats", 8), ("exact-stats", 0)):
            result = subprocess.run([exe, source, str(w), str(h), mode, "2"],
                                    check=True, timeout=10, capture_output=True)
            expected, recon, costs = directional.reference(data, w, h, cap)
            stats = [list(map(int, row.split())) for row in result.stderr.splitlines()]
            if stats != costs or result.stdout != expected:
                raise AssertionError((name, mode, "mode search or coding mismatch", stats, costs))
            path.write_bytes(result.stdout)
            actual = subprocess.check_output([exe, "--decode", path], timeout=10)
            if actual != recon or (local and actual != decode(result.stdout)):
                raise AssertionError((name, mode, "directional reconstruction differs"))
            if max(abs(a-b) for a, b in zip(data, actual)) > cap:
                raise AssertionError((name, mode, "sample error"))
            count += 1
    for w, h, size in [(0, 16, 0), (16, 17, 408), (8, 16, 192), (144, 16, 3456),
                       (16, 16, 383), (16, 16, 385), (16, 144, 3456)]:
        source.write_bytes(bytes(size))
        result = subprocess.run([exe, source, str(w), str(h), "adaptive", "1"], capture_output=True, timeout=10)
        if result.returncode != 4 or result.stdout:
            raise AssertionError((w, h, size, result))
    print(f"Checked {count} IDRs against independent mode search, syntax and RattleAV"
          f"{' plus FFmpeg' if local else ''}. Rejected 7 bad inputs.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp), len(sys.argv) > 2)
