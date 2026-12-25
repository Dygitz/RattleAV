"""Whole-picture comparisons for the progressive Baseline decoder."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from access_units.check import movie, prefix, vcl
from avc.check import picture, record, sequence
from cavlc.check import encode
from inter import special
from intra.inputs import START, frame, pattern, se, ue


def raw(source, annex=None):
    opts = ["-f", "h264", "-i", "-"] if annex is not None else ["-i", source]
    return subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", *opts,
        "-fps_mode", "passthrough", "-pix_fmt", "yuv420p", "-threads", "1", "-f", "rawvideo", "-"
    ], input=annex, timeout=30)


def compare(exe, path, want):
    result = subprocess.run([exe, path], env={"PATH": ""}, capture_output=True, timeout=60)
    assert result.returncode == 0 and not result.stderr, (result.returncode, result.stderr)
    got = result.stdout
    assert len(got) == len(want), (len(got), len(want))
    if got != want:
        i = next(i for i in range(len(got)) if got[i] != want[i])
        raise AssertionError(("byte", i, got[i], want[i]))


def predicted(mode, chroma):
    # Three PCM neighbors give all modes distinct, known reference samples.
    if mode >= 9:
        return ue(mode-8) + ue(chroma) + se(0) + "000011"
    bits = ue(0)
    for p in (0, 1, 4, 5, 2, 3, 6, 7, 8, 9, 12, 13, 10, 11, 14, 15):
        left = mode if p % 4 else 2
        top = mode if p >= 4 else 2
        guess = min(left, top)
        bits += "1" if guess == mode else "0" + f"{mode - (mode > guess):03b}"
    return bits + ue(chroma) + ue(3)


def cases():
    for mode in range(13):
        for chroma in range(4):
            stream = frame(2, 2, [pattern(2), pattern(7), pattern(11), predicted(mode, chroma)])
            _, sps, pps, idr = stream.split(START)
            yield stream, movie(prefix(idr), config=record(sps, pps=(pps,)))
    # Two independently predicted rows, with right and bottom cropping.
    for crop in (None, (0, 2, 0, 3)):
        sps = sequence(poc=2, columns=2, rows=2, crop=crop)
        a = ue(3) + ue(0) + se(0) + "0101"
        b = ue(3) + ue(0) + se(0) + "0111"
        nals = [vcl(payload=a+b), vcl(start=2, payload=b+a)]
        stream = b"".join(START + u for u in (sps, picture(), *nals))
        yield stream, movie(b"".join(map(prefix, nals)), config=record(sps))
    # Intra16x16 AC and DC with deblocking on every edge and nonzero offsets.
    for q in (0, 19, 30, 43, 51):
        ac = encode([1] + [0]*14, 0)
        mb = (ue(23) + ue(0) + se(0) + encode([1, -1] + [0]*14, 0) + ac*16
              + encode([1, 0, -1, 0], 0)*2 + ac*8)
        stream = frame(2, 2, [se(1)+se(-1)] + [mb]*4, deblock=0, qp=q)
        _, sps, pps, idr = stream.split(START)
        yield stream, movie(prefix(idr), config=record(sps, pps=(pps,)))


def pinned(exe, path, reference):
    # Digest of the concatenated raw outputs from FFmpeg 7.1.6-0+deb13u1.
    digest = sha256()
    for i, (stream, container) in enumerate(cases(), 1):
        path.write_bytes(container)
        pixels = subprocess.check_output([exe, path], timeout=10)
        if reference:
            assert pixels == raw(None, stream), i
        digest.update(pixels)
    assert digest.hexdigest() == "0bc7c8bd033452945e2d0526fa914388cc3c2aa2c2c1718df8dfa2ef10d11c95", digest.hexdigest()
    print(f"Matched all visible samples in {i} pinned IDRs.")


def invalid(exe, path):
    desc = record(sequence(columns=1, rows=1, poc=2))
    dc = ue(3) + ue(0) + se(0) + "1"
    cases = [ue(26), ue(1) + ue(0) + "11", ue(3) + ue(4) + "11",
             ue(0) + "1"*16 + ue(0) + ue(48), ue(25) + "1", dc+"1", dc*2,
             ue(3) + ue(0) + se(26) + "1", ue(3) + ue(0) + se(-27) + "1"]
    blobs = [movie(prefix(vcl(payload=x)), config=desc) for x in cases]
    # Missing last MB, or a second slice that claims an already covered MB.
    larger = record(sequence(columns=2, rows=1, poc=2))
    blobs += [movie(prefix(vcl(payload=dc)), config=larger),
              movie(prefix(vcl(payload=dc*2)) + prefix(vcl(start=1, payload=dc)), config=larger)]
    for i, data in enumerate(blobs):
        path.write_bytes(data)
        r = subprocess.run([exe, path], timeout=10, capture_output=True)
        assert r.returncode == 1 and not r.stdout, (i, r.returncode)
    print(f"Rejected {len(blobs)} invalid pictures before returning samples.")


def generated(exe, path, size, count, slices, gop, extra=""):
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
        "-i", f"testsrc2=s={size}:r=25", "-frames:v", str(count), "-c:v", "libx264",
        "-threads:v", "1", "-profile:v", "baseline", "-refs", "1", "-bf", "0",
        "-g", str(gop), "-sc_threshold", "0", "-x264-params", f"slices={slices}:aud=1{extra}", path,
    ], timeout=30, check=True)
    expected = raw(path)
    w, h = map(int, size.split("x"))
    assert len(expected) == w*h*3*count//2
    compare(exe, path, expected)
    print(f"{size} matched FFmpeg on {count} pictures with {slices} slice(s) each.")


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    reference = len(sys.argv) > 2
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "test.mp4"
        pinned(exe, path, reference)
        invalid(exe, path)
        special(exe, path, reference)
        if reference:
            generated(exe, path, "64x64", 3, 1, 1, ":no-deblock=1")
            generated(exe, path, "318x182", 4, 3, 1)
            generated(exe, path, "1920x1080", 1, 4, 1)
            generated(exe, path, "318x182", 24, 3, 9)
            generated(exe, path, "640x360", 20, 1, 20, ":partitions=all")
            generated(exe, path, "1920x1080", 3, 4, 12)
