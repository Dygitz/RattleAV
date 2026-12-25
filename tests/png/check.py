"""Generate PNGs from known pixel bytes and compare the decoded rows with FFmpeg."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib


SIGNATURE = b"\x89PNG\r\n\x1a\n"


def chunk(tag, body=b""):
    return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))


def header(width, height, color=2, depth=8, interlace=0):
    return chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, interlace))


END = chunk(b"IEND")


def residuals(raw, stride, step, kinds):
    result = bytearray()
    for y, kind in enumerate(kinds):
        result.append(kind)
        for x in range(stride):
            i = stride * y + x
            a = raw[i - step] if x >= step else 0
            b = raw[i - stride] if y else 0
            c = raw[i - stride - step] if y and x >= step else 0
            estimate = a + b - c
            paeth = min((a, b, c), key=lambda value: abs(estimate - value))
            prediction = (0, a, b, (a + b) // 2, paeth)[kind]
            result.append((raw[i] - prediction) % 256)
    return bytes(result)


def images():
    for step, color, fmt in ((3, 2, "rgb24"), (4, 6, "rgba")):
        for width in (1, 7):
            for kind in range(5):
                name = f"{fmt}-{width}-filter{kind}"
                stride = width * step
                raw = bytes((i * 233 + i * i * 3 + 251) % 256 for i in range(5 * stride))
                packed = zlib.compress(residuals(raw, stride, step, [kind] * 5))
                # Split across the zlib header, block data and Adler-32.
                parts = [packed[:1], b"", packed[1:5], packed[5:-2], packed[-2:]]
                data = b"".join(chunk(b"IDAT", part) for part in parts)
                yield name, SIGNATURE + header(width, 5, color) + data + END, raw, fmt
        # Paeth tie cases and a change of filter on every row.
        # At (1, 1) the first channels have (left, up, corner) equal
        # to (0, 3, 2) and (3, 0, 2). Both tie with the corner.
        raw = bytearray((i * 157 + 13) % 256 for i in range(step * 4 * 5))
        raw[:2] = bytes([2, 2])
        raw[step:step + 2] = bytes([3, 0])
        raw[4 * step:4 * step + 2] = bytes([0, 3])
        data = zlib.compress(residuals(raw, 4 * step, step, [0, 4, 2, 3, 1]))
        yield (fmt + "-mixed", SIGNATURE + header(4, 5, color) +
               chunk(b"PLTE", bytes(3)) + chunk(b"IDAT", data) +
               chunk(b"tEXt", b"Comment\x00example") + END, raw, fmt)


def malformed():
    h = header(1, 1)
    raw = b"\x00\xff\x00\x7f"
    z = zlib.compress(raw)
    d = chunk(b"IDAT", z)
    ancillary = chunk(b"teSt", b"ignored")
    base = h + d + END
    for name, content in [
        ("order", d + h + END), ("duplicate", h + base), ("no-data", h + END),
        ("header-size", chunk(b"IHDR", bytes(12)) + d + END),
        ("width-zero", header(0, 1) + d + END), ("no-end", h + d),
        ("broken-run", h + d + ancillary + d + END), ("invalid-name", h + chunk(b"te1t") + d + END),
        ("reserved", h + chunk(b"test") + d + END), ("trailing", base + b"x"),
        ("end-data", h + d + chunk(b"IEND", b"x")), ("late-palette", h + d + chunk(b"PLTE", bytes(3)) + END),
        ("palette-size", h + chunk(b"PLTE", bytes(4)) + d + END),
        ("filter", h + chunk(b"IDAT", zlib.compress(b"\x05" + raw[1:])) + END),
        ("length", h + b"\xff\xff\xff\xffIDAT" + END),
    ]:
        yield name, SIGNATURE + content, "Malformed"
    for name, start in [
        ("grayscale", header(1, 1, 0)), ("indexed", header(1, 1, 3)),
        ("depth", header(1, 1, depth=16)), ("adam7", header(1, 1, interlace=1)),
        ("critical", h + chunk(b"TEST")), ("animation", h + chunk(b"acTL", bytes(8))),
        ("transparency", h + chunk(b"tRNS", bytes(6))),
    ]:
        yield name, SIGNATURE + start + d + END, "Unsupported"
    for name, packed in [("short-row", zlib.compress(raw[:-1])), ("long-row", zlib.compress(raw + b"x")),
                         ("adler", z[:-1] + bytes([z[-1] ^ 1])), ("truncated-zlib", z[:-2]),
                         ("concatenated", z + z)]:
        yield name, SIGNATURE + h + chunk(b"IDAT", packed) + END, "Compressed"
    for name, before, target, after in [("header", b"", h, d + END), ("data", h, d, END),
                                        ("ancillary", h, ancillary, d + END), ("end", h + d, END, b"")]:
        bad = target[:-1] + bytes([target[-1] ^ 1])
        yield name + "-crc", SIGNATURE + before + bad + after, "Checksum"
    for w, height in [(16385, 1), (16384, 16384)]:
        yield "oversize", SIGNATURE + header(w, height) + d + END, "Limit"
    yield "signature", bytes(8) + base, "Malformed"
    for i in range(len(SIGNATURE + base)):
        yield f"prefix-{i}", (SIGNATURE + base)[:i], "Malformed"


def check(binary, path, reference):
    good = bad = 0
    for name, data, expected, fmt in images():
        path.write_bytes(data)
        result = subprocess.run([binary, path], capture_output=True, timeout=10)
        if (result.returncode, result.stdout, result.stderr) != (0, expected, b""):
            raise AssertionError((name, result))
        if reference:
            pixels = subprocess.check_output([
                "ffmpeg", "-nostdin", "-v", "error", "-i", path, "-frames:v", "1",
                "-pix_fmt", fmt, "-threads", "1", "-f", "rawvideo", "-"], timeout=15)
            if result.stdout != pixels:
                raise AssertionError(f"{name}: decoded pixels differ from FFmpeg")
        good += 1
    for name, data, error in malformed():
        path.write_bytes(data)
        result = subprocess.run([binary, path], capture_output=True, timeout=10)
        code = 5 if error in ("Unsupported", "Limit") else 4
        if (result.returncode, result.stdout, result.stderr) != (code, b"", (error + "\n").encode()):
            raise AssertionError((name, error, result))
        bad += 1
    print(f"Checked {good} PNGs{' against FFmpeg' if reference else ''} and {bad} rejected inputs.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp) / "image.png", len(sys.argv) > 2)
