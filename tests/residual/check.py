"""Cross-check one-block coefficients against matrices and whole IDRs against decoders."""
import csv
from hashlib import sha256
from math import log10
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from access_units.check import movie, prefix
from avc.check import record
from encoder.frames import corpus
from intra.inputs import START, ue, se
from putvlc.check import read_block


# Each row is an output basis vector of a direct 2-D transform.
T = ((1, 1, 1, 1), (2, 1, -1, -2), (1, -1, -1, 1), (1, -2, 2, -1))
H = (T[0], (1, 1, -1, -1), T[2], (1, -1, 1, -1))
H2 = ((1, 1), (1, -1))
SCAN = (0, 1, 4, 8, 5, 2, 3, 6, 9, 12, 13, 10, 7, 11, 14, 15)
SCALES = ((10, 11, 13, 14, 16, 18), (13, 14, 16, 18, 20, 23), (16, 18, 20, 23, 25, 29))


def matrix(values, basis):
    n = len(basis)
    return [sum(left[i]*right[j]*values[i*n+j] for i in range(n) for j in range(n))
            for left in basis for right in basis]


def nearest(n, d):
    v, rem = divmod(abs(n), d)
    return (-1 if n < 0 else 1) * (v + (2*rem >= d))


def coefficients(samples, n, qp):
    def scale(i):
        return SCALES[(i % 2) + ((i//4) % 2)][qp % 6] << (qp//6)
    blocks = []
    for y in range(0, n, 4):
        for x in range(0, n, 4):
            src = [samples[j*n+i] - 128 for j in range(y, y+4) for i in range(x, x+4)]
            blocks.append(matrix(src, T))
    dc = matrix([b[0] for b in blocks], H if n == 16 else H2)
    dc = ([nearest(dc[k], scale(0)) for k in SCAN] if n == 16 else
          [nearest(2*v, scale(0)) for v in dc] + [0]*12)
    norms = (4, 5, 4, 5)
    ac = [[0] + [nearest(b[k]*64, scale(k)*norms[k//4]*norms[k % 4])
                 for k in SCAN[1:]] for b in blocks]
    return dc, ac


def inspect_idr(data, unit, qp, ident):
    # A 16x16 IDR has no neighbors. All three prediction planes are 128.
    qc = min(29, qp) + sum(qp > i for i in (30, 31, 32, 34, 35, 37, 39, 41, 44, 47))
    planes = [coefficients(data[:256], 16, qp),
              coefficients(data[256:320], 8, qc), coefficients(data[320:], 8, qc)]
    y_ac = any(any(b) for b in planes[0][1])
    chroma = 2 if any(any(b) for _, ac in planes[1:] for b in ac) else int(
        any(any(dc) for dc, _ in planes[1:]))
    header = ue(0)+ue(7)+ue(0)+"0000"+ue(ident)+"00"+se(0)+ue(1)
    kind = 3 + 12*y_ac + 4*chroma
    header += ue(kind)+ue(0)+se(0)
    payload = unit[1:].replace(b"\0\0\x03", b"\0\0")
    bits = "".join(f"{x:08b}" for x in payload)
    assert bits.startswith(header), (qp, ident, kind, bits[:len(header)])
    at = len(header)

    def block(size, nc, expected):
        nonlocal at
        vals, count = read_block(bits[at:], size, nc)
        if vals != expected:
            raise AssertionError((qp, ident, size, nc, at, expected, vals))
        at += count

    def ac_blocks(index):
        order = (0, 1, 4, 5, 2, 3, 6, 7, 8, 9, 12, 13, 10, 11, 14, 15) if not index else range(4)
        n = 4 if not index else 2
        counts = {}
        for p in order:
            neighbors = [counts[a] for a in (p-1, p-n) if a in counts and
                         (a != p-1 or p % n != 0)]
            nc = (sum(neighbors)+len(neighbors)//2)//len(neighbors) if neighbors else 0
            coeff = planes[index][1][p]
            block(15, nc, coeff)
            counts[p] = sum(v != 0 for v in coeff)

    block(16, 0, planes[0][0])
    if y_ac:
        ac_blocks(0)
    if chroma:
        for dc, _ in planes[1:]:
            block(4, 0, dc)
        if chroma == 2:
            ac_blocks(1)
            ac_blocks(2)
    assert bits[at:] == "1" + "0"*((-at-1) % 8), (qp, at)


def samples(photos):
    if photos:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"benchmarks"))
        from photos import crops
        for name, w, h, data in crops():
            for q in (12, 18, 24, 30, 36, 42, 48):
                yield name, w, h, data, q
        return
    rng = Random(81)
    for q in range(12, 49):
        yield "scan", 16, 16, rng.randbytes(384), q
    for q in (12, 24, 36, 48):
        for level in (0, 128, 255):
            yield "flat", 16, 16, bytes([level])*384, q
        # Both chroma DC vectors are zero. Cb AC still requires both planes' tokens.
        yield "ac-only", 16, 16, bytes([128])*256 + bytes([1, 255])*32 + bytes([128])*64, q
        yield "odd-grid", 48, 32, rng.randbytes(48*32*3//2), q
    for name, w, h, data in corpus():
        for q in (12, 18, 24, 30, 36, 42, 48):
            yield name, w, h, data, q


def score(name, data, recon, qp, encoded):
    n = len(data)*2//3
    result = dict(image=name, qp=qp, bytes=len(encoded))
    for tag, a, b in [("y", 0, n), ("cb", n, n+n//4), ("cr", n+n//4, len(data))]:
        error = sum((i-j)**2 for i, j in zip(data[a:b], recon[a:b]))
        result[tag+"_sse"] = error
        result[tag+"_psnr"] = f"{10*log10(255**2*(b-a)/error):.3f}" if error else "exact"
    result["sha256"] = sha256(encoded).hexdigest()
    return result


def run(exe, root, external, picture, photos):
    out = []
    src = root/"input.yuv"
    clip = root/"clip.mp4"
    for i, (name, w, h, data, q) in enumerate(samples(photos)):
        ident = 0 if w == h == 128 else (255 if i == 0 else i % 2)
        src.write_bytes(data)
        cmd = [exe, src, str(w), str(h), str(q), str(ident)]
        raw = subprocess.check_output(cmd, timeout=10)
        recon, encoded = raw[:len(data)], raw[len(data):]
        assert len(recon) == len(data) and 0 < len(encoded) <= 65536
        empty, sps, pps, unit = encoded.split(START)
        assert not empty and (sps[0], pps[0], unit[0]) == (103, 104, 101)
        if w == h == 16:
            inspect_idr(data, unit, q, ident)
        clip.write_bytes(movie(prefix(unit), config=record(sps, pps=(pps,))))
        got = subprocess.check_output([picture, clip], timeout=10)
        assert recon == got, (name, q, "RattleAV")
        if external:
            got = subprocess.check_output([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-f", "h264",
                "-i", "-", "-threads", "1", "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"],
                input=encoded, timeout=20)
            assert recon == got, (name, q, "FFmpeg")
        if w == h == 128:
            out.append(score(name, data, recon, q, encoded))
    invalid = [(16, 16, 11, 384), (16, 16, 49, 384), (16, 16, 24, 383),
               (16, 16, 24, 385), (15, 16, 24, 360), (144, 16, 24, 3456), (16, 0, 24, 0)]
    for w, h, q, size in invalid:
        src.write_bytes(bytes(size))
        p = subprocess.run([exe, src, str(w), str(h), str(q), "0"], capture_output=True, timeout=10)
        assert p.returncode == 4 and not p.stdout
    return i+1, out


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    picture = binary.with_name("picture")
    external = len(sys.argv) > 2
    with tempfile.TemporaryDirectory() as folder:
        count, results = run(binary, Path(folder), external, picture, "--photos" in sys.argv)
    if "--csv" in sys.argv:
        writer = csv.DictWriter(sys.stdout, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    else:
        table = Path(__file__).resolve().parents[2]/"benchmarks"/"residual.csv"
        with table.open(newline="") as f:
            recorded = list(csv.DictReader(f))
        assert recorded == [{k: str(v) for k, v in row.items()} for row in results], table
        print(f"Checked {count} quantized IDRs, scan order at QP 12–48 and {len(results)} rate points.")
        print("RattleAV matched every reconstructed plane.")
        if external:
            print("FFmpeg matched every reconstructed plane.")
