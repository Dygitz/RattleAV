"""Decode the complete access-unit stream and every independently seekable suffix."""
from pathlib import Path
import random
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from access_units.check import movie, prefix
from avc.check import record
from intra.inputs import START


def shift(src, w, h, dx, dy):
    """Integer-grid motion with repeated edges on each plane."""
    dst = bytearray()
    for start, sub in [(0, 1), (w*h, 2), (w*h*5//4, 2)]:
        cols, rows = w//sub, h//sub
        for j in range(rows):
            row = start + min(max(j+dy//sub, 0), rows-1)*cols
            dst.extend(src[row + min(max(i+dx//sub, 0), cols-1)] for i in range(cols))
    return bytes(dst)


def encode(exe, path, w, h, qp, gop, frames, force=()):
    durations = [3003 if i % 3 else 6006 for i in range(len(frames))]
    if len(frames) > 20:
        durations[1] = 2**32 - 1  # Accumulated PTS must not wrap at 32 bits.
    durations[-1] = 1
    schedule = [v for i, d in enumerate(durations) for v in (str(d), str(int(i in force)))]
    path.write_bytes(b"".join(frames))
    result = subprocess.run([exe, path, str(w), str(h), str(qp), str(gop), "90000", *schedule],
                            check=True, capture_output=True, timeout=60)
    lines = result.stderr.splitlines()
    assert len(lines) == len(frames)
    packets, recon, counts = [], [], []
    pos = pts = age = 0
    n = w*h*3//2
    for i, line in enumerate(lines):
        size, scale, ts, length, flag, num, skip, inter, intra, pcm = map(int, line.split())
        key = not i or i in force or age >= gop
        if key:
            age = 0
        assert (scale, ts, length, flag, num) == (90000, pts, durations[i], int(key), age % 16)
        assert skip+inter+intra+pcm == (0 if key else w*h//256)
        assert 0 < size <= 65536
        packet = result.stdout[pos:pos+size]
        assert packet.startswith(START + (b"\x67" if key else b"\x41"))
        pos += size
        packets.append(packet)
        recon.append(result.stdout[pos:pos+n])
        counts.append((skip, inter, intra, pcm))
        pos += n
        pts += length
        age += 1
    assert pos == len(result.stdout)
    return packets, recon, counts


def verify(exe, path, encoded, ffmpeg):
    packets, recon, _ = encoded
    sync = []
    samples = []
    config = None
    for i, packet in enumerate(packets):
        units = packet.split(START)
        filler = b""
        if units[-1].startswith(b"\x0c"):
            filler = prefix(units.pop())
        if packet.startswith(START+b"\x67"):
            _, sps, pps, nal = units
            assert nal[0] == 0x65
            cfg = record(sps, pps=(pps,))
            assert not config or cfg == config
            config = cfg
            sync.append(i)
        else:
            _, nal = units
            assert nal[0] == 0x41
        samples.append(prefix(nal) + filler)
    assert sync[0] == 0
    for start in sync:
        # The packet clock is tested above. This wrapper supplies only the
        # access-unit boundaries, parameter sets and rebased sync table.
        points = [i-start+1 for i in sync if i >= start]
        path.write_bytes(movie(*samples[start:], config=config, sync=points))
        got = subprocess.check_output([exe, "--decode", path], timeout=30)
        want = b"".join(recon[start:])
        assert got == want, ("RattleAV", start)
        if ffmpeg:
            raw = subprocess.check_output([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
                "-f", "h264", "-i", "-", "-fps_mode", "passthrough", "-threads", "1",
                "-pix_fmt", "yuv420p", "-f", "rawvideo", "-",
            ], input=b"".join(packets[start:]), timeout=30)
            assert raw == want, ("FFmpeg", start)
    return len(sync)


def run(exe, root, ffmpeg):
    subprocess.run([exe], check=True, timeout=30)
    path = root / "raw.yuv"
    wrapped = root / "wrapped.mp4"
    rng = random.Random(82)
    w, h = 48, 32
    n = w*h*3//2
    neutral = bytes([128])*n
    texture = rng.randbytes(n)
    # A hard cut forces I_PCM. The next two pictures exercise both ends
    # of the search grid and repeated border samples.
    forward = shift(texture, w, h, 4, -4)
    backward = shift(forward, w, h, -4, 4)
    frames = [neutral, neutral, texture, forward, backward, backward]
    # Keep one quantized intra block surrounded by both moving and skipped blocks.
    hybrid = bytearray(shift(backward, w, h, 2, 0))
    for j in range(16):
        hybrid[j*w:j*w+16] = backward[j*w:j*w+16]
        hybrid[j*w+16:j*w+32] = bytes([32])*16
    for base in (w*h, w*h*5//4):
        for j in range(8):
            a = base + j*(w//2)
            hybrid[a:a+8] = backward[a:a+8]
    frames.extend([bytes(hybrid), texture, neutral, texture, texture, neutral,
                   neutral, neutral, forward, backward])
    args = (exe, path, w, h, 30, 7, frames, (8, 9))
    encoded = encode(*args)
    assert encoded == encode(*args), "non-deterministic output"
    _, recon, counts = encoded
    assert counts[1] == (6, 0, 0, 0) and counts[2] == (0, 0, 0, 6)
    # The two lower-right blocks can infer the nonzero shift from neighbors.
    assert counts[3] == counts[4] == (2, 4, 0, 0) and counts[5] == (6, 0, 0, 0)
    assert counts[6] == (3, 2, 1, 0), counts[6]
    assert recon[2:6] == frames[2:6]
    starts = verify(exe, wrapped, encoded, ffmpeg)
    total = len(frames)

    # One-block score on the PCM boundary, followed by one unit above.
    # A tie must choose skip, and the next decision must read the previous
    # reconstruction (still neutral), not the nearly identical source.
    flat = bytes([128])*384
    tied = bytes([239, 129, 129, 129]) + flat[4:]   # 111² + 3 = 4*(9 + 3072)
    above = tied[:4] + bytes([129]) + flat[5:]
    encoded = encode(exe, path, 16, 16, 48, 10, [flat, tied, above])
    assert encoded[1] == [flat, flat, above]
    assert encoded[2][1:] == [(1, 0, 0, 0), (0, 0, 0, 1)]
    starts += verify(exe, wrapped, encoded, ffmpeg)
    total += 3

    # A 64-block skip run must copy the quantized IDR. Force a full-sized
    # PCM packet with heavy emulation prevention after the second IDR.
    noise = rng.randbytes(24576)
    black = bytes(len(noise))
    stressed = bytearray(noise)
    for y in range(0, 128, 16):
        for x in range(0, 128, 16):
            k = 128*y+x
            stressed[k:k+8] = bytes(8)
    encoded = encode(exe, path, 128, 128, 12, 3, [noise]*4 + [black, stressed])
    packets, recon, counts = encoded
    assert counts[1] == (64, 0, 0, 0) and noise != recon[0] == recon[1]
    assert counts[4] == (0, 0, 64, 0) and len(packets[4]) < 200
    assert counts[5] == (0, 0, 0, 64) and recon[5] == stressed, counts[5]
    assert len(packets[5]) > len(stressed) and b"\x00\x00\x03" in packets[5]
    starts += verify(exe, wrapped, encoded, ffmpeg)
    total += 6

    # Alternate literal and quantized cells so CAVLC sees PCM from the
    # top and left. Only the previous reconstruction feeds the next P.
    w, h = 64, 48
    scene = bytearray(rng.randbytes(w*h*3//2))
    for base, scale in ((0, 1), (w*h, 2), (w*h*5//4, 2)):
        stride = w//scale
        for j in range(h//scale):
            for i in range(stride):
                if (i*scale//16 + j*scale//16) % 2:
                    scene[base + j*stride+i] = (32 + (i + 2*j)%32) if not base else 128
    plain = bytes([128])*len(scene)
    encoded = encode(exe, path, w, h, 24, 8, [plain, scene, scene, plain, plain])
    starts += verify(exe, wrapped, encoded, ffmpeg)
    _, recon, counts = encoded
    assert counts[1] == (0, 0, 7, 5) and counts[2] == (12, 0, 0, 0)
    assert scene != recon[1] == recon[2]
    assert counts[3] == (0, 0, 12, 0) and counts[4] == (12, 0, 0, 0)
    total += 5

    # Four-bit frame_num wraps without an IDR. Also exercise an explicit
    # all-IDR stream, both narrow and wide frames, and several QPs.
    for w, h, qp, gop, length in [(16, 16, 48, 255, 257),
                                   (16, 32, 24, 1, 3), (64, 16, 36, 4, 10)]:
        frames = [bytes([128])*(w*h*3//2)]*length
        encoded = encode(exe, path, w, h, qp, gop, frames)
        assert all(c == (0, 0, 0, 0) if i % gop == 0 else c == (w*h//256, 0, 0, 0)
                   for i, c in enumerate(encoded[2]))
        starts += verify(exe, wrapped, encoded, ffmpeg)
        total += length
    from pacing import check_rate
    check_rate(exe, root, verify, ffmpeg)
    print(f"Compared {total} timed pictures from {starts} IDR starts with RattleAV"
          f"{' and FFmpeg' if ffmpeg else ''}.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp), len(sys.argv) > 2)
