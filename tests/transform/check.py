"""Cross-check signed blocks with a matrix model and complete IDRs with FFmpeg."""
from pathlib import Path
from random import Random
from struct import pack, unpack
import subprocess
import sys
import tempfile

from entropy import encode, table_vectors
from syntax import frame, se, ue


# Separate reference by output position. Each row gives the multipliers at
# even/even, mixed and odd/odd positions for one remainder.
EVEN = (10, 11, 13, 14, 16, 18)
MIXED = (13, 14, 16, 18, 20, 23)
ODD = (16, 18, 20, 23, 25, 29)
SCALE = (EVEN, MIXED, EVEN, MIXED, MIXED, ODD, MIXED, ODD) * 2
RASTER_TO_SCAN = (0, 1, 5, 6, 2, 4, 7, 12, 3, 8, 11, 13, 9, 10, 14, 15)
H = ((1, 1, 1, 1), (1, 1, -1, -1), (1, -1, -1, 1), (1, -1, 1, -1))
H2 = ((1, 1), (1, -1))
NEUTRAL = bytes([128]) * 16


def chroma(q, off=0):
    index = max(0, min(q + off, 51))
    # Largest input index mapping to each successive output above 28.
    return min(index, 29) + sum(index > t for t in (30, 31, 32, 34, 35, 37, 39, 41, 44, 47))


def matrix_dc(q, coefficients, basis):
    width = len(basis)
    scale = EVEN[q % 6] * 2 ** (q // 6)
    src = [coefficients[i] for i in RASTER_TO_SCAN] if width == 4 else coefficients
    out = []
    for row in basis:
        for col in basis:
            v = sum(row[i] * col[j] * src[i * width + j]
                    for i in range(width) for j in range(width))
            out.append((v * scale + (2 if width == 4 else 0)) // width)
    return out


def spatial(q, coeff, dc=None):
    def horizontal(a, b, c, d):
        return (a+b+c+d//2, a+b//2-c-d, a-b//2-c+d, a-b+c-d//2)

    scaled = [coeff[s] * table[q % 6] * 2 ** (q // 6)
              for s, table in zip(RASTER_TO_SCAN, SCALE)]
    if dc is not None:
        scaled[0] = dc
    rows = [horizontal(*scaled[i:i+4]) for i in range(0, 16, 4)]
    cols = [horizontal(*col) for col in zip(*rows)]
    return [(v + 32) // 64 for row in zip(*cols) for v in row]


def record(op, qp, coeff=(), dc=0, pred=NEUTRAL, off=0, bits=None, nc=0):
    if bits is None:
        payload = pack("<16i", *coeff, *([0] * (16 - len(coeff))))
        size = 0
    else:
        s = bits + "1"
        s += "0" * (-len(s) % 8)
        size = len(s) // 8
        payload = int(s, 2).to_bytes(size, "big").ljust(64, b"\0")
    return pack("<BBbBh", op, qp, off if op == 4 else nc, size, dc) + pred + payload


def run(exe, path, cases):
    path.write_bytes(b"".join(cases))
    res = subprocess.run([exe, path], timeout=30, capture_output=True, check=True)
    assert len(res.stdout) == 48 * len(cases)
    return [(list(unpack("<16h", res.stdout[i:i+32])), res.stdout[i+32:i+48])
            for i in range(0, len(res.stdout), 48)]


def vectors(exe, path):
    rng = Random(682024)
    tests = []

    def add(op, qp, values, expected, dc=0, off=0):
        pred = bytes([0, 255, 1, 254] + [rng.randrange(256) for _ in range(12)])
        data = record(op, qp, values, dc, pred, off)
        delta = expected + [0] * (16 - len(expected))
        pixels = bytes(min(255, max(0, p + d)) for p, d in zip(pred, delta))
        tests.append((data, (delta, pixels)))

    for qp in range(52):
        for off in range(-12, 13):
            add(4, qp, [], [chroma(qp, off)], off=off)
        for pos in range(16):
            for sign in (-1, 1):
                v = [0] * 16
                v[pos] = sign
                add(0, qp, v, spatial(qp, v))
                add(2, qp, v, matrix_dc(qp, v, H))
                if pos < 4 and qp <= 39:
                    add(3, qp, v[:4], matrix_dc(qp, v, H2))
        for _ in range(12):
            limit = max(1, 64 >> (qp // 6))
            v = [rng.randint(-limit, limit) for _ in range(16)]
            # At high QP use sparse coefficients to stay inside the AVC bounds.
            if qp >= 42:
                for i in rng.sample(range(16), 12):
                    v[i] = 0
            add(0, qp, v, spatial(qp, v))
            add(2, qp, v, matrix_dc(qp, v, H))
            v[0] = 0
            dc = rng.randint(-400, 400)
            add(1, qp, v, spatial(qp, v, dc), dc)
            if qp <= 39:
                add(3, qp, v[:4], matrix_dc(qp, v, H2))
    for x in (-32768, -97, -96, -33, -32, 31, 32, 32735):
        add(1, 0, [], [(x + 32) // 64] * 16, x)
    results = run(exe, path, [data for data, _ in tests])
    for k, (actual, (data, expected)) in enumerate(zip(results, tests)):
        if actual != expected:
            raise AssertionError((k, data[:6], expected, actual))
    print(f"{len(tests)} transform, signed residual, chroma QP and clipping vectors passed.")


def invalid(exe, path):
    bad = [record(0, 52), record(2, 52), record(3, 40), record(4, 52),
           record(4, 0, off=-13), record(4, 51, off=13), record(1, 1, [1]),
           record(1, 3, dc=32736), record(0, 0, [2**31 - 1]), record(0, 51, [-2**31]),
           record(0, 0, [2500, 0, 0, 0, 0, 1500]), record(0, 0, [3000, -300]),
           record(2, 0, [20000, 20000]), record(3, 0, [-20000, -20000]),
           record(2, 51, [100]), record(3, 39, [1000]), record(1, 0, bits="000000")]
    for i, case in enumerate(bad):
        path.write_bytes(record(0, 0) + case)
        r = subprocess.run([exe, path], capture_output=True, timeout=10)
        if r.returncode != 4 or r.stdout:
            raise AssertionError((i, r))
    print(f"Rejected {len(bad)} invalid blocks without returning partial output.")


def ffmpeg(stream):
    return subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-f", "h264",
        "-i", "-", "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-threads", "1",
        "-f", "rawvideo", "-"
    ], input=stream, timeout=20)


def codewords(exe, path):
    """Ground the test encoder's VLCs in a separate decoder at QP 24."""
    packets = bytearray()
    records = []
    targets = []
    for scan, nc in table_vectors():
        # Keep table cases with small levels. The larger escapes and AC slots
        # have their own tests. QP 24 gives visible corrections without clipping.
        if len(scan) == 15 or max(map(abs, scan)) > 2:
            continue
        bits = encode(scan, nc)
        if len(scan) == 16:
            # Intra4x4, first 8x8 coded. The second 4x4 block uses its
            # left neighbor's coefficient count as the context, then predicts
            # the mean of the neighbor's four rightmost samples.
            left = [1] * nc + [0] * (16 - nc)
            n = sum(x != 0 for x in scan)
            syntax = ue(0) + "1" * 16 + ue(0) + ue(29) + se(0)
            syntax += encode(left, 0) + bits
            syntax += encode([0] * 16, nc) + encode([0] * 16, (n+1)//2)
            mean = 128 + (sum(spatial(24, left)[3::4]) + 2) // 4
            records.append(record(0, 24, pred=bytes([mean])*16, bits=bits, nc=nc))
            targets.append([16*i+j for i in range(4) for j in range(4, 8)])
        else:
            # Intra16x16, chroma DC only. Sample the origin of each Cb block.
            syntax = ue(7) + ue(0) + se(0) + encode([0] * 16, 0) + bits + encode([0] * 4, 0)
            records.append(record(3, 24, bits=bits))
            targets.append([256, 260, 288, 292])
        packets.extend(frame(1, 1, [syntax], qp=24))

    expected = ffmpeg(packets)
    assert len(expected) == len(records) * 384
    for i, (delta, pixels) in enumerate(run(exe, path, records)):
        ref = bytes(expected[i*384+j] for j in targets[i])
        if len(ref) == 4:
            pixels = bytes(128 + (d+32)//64 for d in delta[:4])
        if pixels != ref:
            raise AssertionError(("VLC picture", i, pixels, ref))
    print(f"Selected luma and chroma samples matched FFmpeg in {len(records)} VLC pictures.")


def pictures(exe, path):
    """Each single-macroblock IDR predicts 128, carries luma and chroma AC/DC,
    and disables deblocking. Compare the same compressed blocks in both paths.
    """
    def ac(i, width, q):
        # One nonzero per block keeps nC below 2 throughout.
        levels = [0] * 15
        mag = 1 + (q < 30) * (i % 3)
        levels[(q + i * width) % 15] = mag if (q + i) % 2 else -mag
        return encode(levels, 0)

    scans = []
    stream = bytearray()
    for q in range(52):
        y = [0] * 16
        y[q % 5] = 1
        y[10 + q % 6] = -1
        dc = [encode(y, 0), encode([-1, 0, 1, 0], 0), encode([1, 1, -1, 0], 0)]
        low = chroma(q)
        groups = [[ac(i, 7, q) for i in range(16)],
                  [ac(i, 4, low) for i in range(4)], [ac(i, 2, low) for i in range(4)]]
        # Type 23 is Intra16x16 DC prediction, chroma pattern 2, luma pattern 15.
        body = ue(23) + ue(0) + se(0) + dc[0] + "".join(groups[0])
        body += dc[1] + dc[2] + "".join(groups[1] + groups[2])
        stream.extend(frame(1, 1, [body], qp=q))
        for plane, blocks in enumerate(groups):
            scans.append((plane, q if not plane else low, dc[plane], blocks))

    coeffs = run(exe, path, [record(3 if p else 2, q, bits=bits) for p, q, bits, _ in scans])
    records = []
    # Luma bitstream order groups four 4x4 blocks per 8x8 quadrant.
    luma = (0, 1, 4, 5, 2, 3, 6, 7, 8, 9, 12, 13, 10, 11, 14, 15)
    for (plane, q, _, group), (dc, _) in zip(scans, coeffs):
        order = range(4) if plane else luma
        for i, bits in zip(order, group):
            records.append(record(1, q, dc=dc[i], bits=bits))

    results = iter(run(exe, path, records))
    actual = bytearray()
    for plane, _, _, _ in scans:
        order = range(4) if plane else luma
        width = 8 if plane else 16
        raster = bytearray(width * width)
        for i in order:
            _, pixels = next(results)
            y, x = divmod(i, width // 4)
            for j in range(4):
                start = (4*y + j) * width + 4*x
                raster[start:start+4] = pixels[4*j:4*j+4]
        actual.extend(raster)

    expected = ffmpeg(stream)
    assert len(actual) == len(expected) == 52 * 384
    for i, (a, b) in enumerate(zip(actual, expected)):
        if a != b:
            raise AssertionError(("QP, sample", divmod(i, 384), a, b))
    print("CAVLC and transforms matched FFmpeg on all 19,968 samples across QP 0 through 51.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "blocks"
        vectors(binary, path)
        invalid(binary, path)
        if len(sys.argv) > 2:
            pictures(binary, path)
            codewords(binary, path)
