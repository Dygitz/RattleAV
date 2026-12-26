"""Recompute the byte reservoir and verify the actual stream, including padding."""
import json
from random import Random
import subprocess

START = b"\x00\x00\x00\x01"


def exercise(exe, path, w, h, frames, bps, durations, gop, forced=(), scale=90000):
    path.write_bytes(b"".join(frames))
    schedule = [arg for i, d in enumerate(durations) for arg in (str(d), str(int(i in forced)))]
    cmd = [exe, "--rate", path, str(w), str(h), str(bps), str(gop), str(scale), *schedule]
    result = subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    rows = result.stderr.splitlines()
    assert len(rows) == len(frames) == len(durations)
    pos = ticks = age = 0
    n = w*h*3//2
    credit = bps//160
    packets, recon, qps, fills, points = [], [], [], [], [(0, 0)]
    for i, line in enumerate(rows):
        qp, fill, size, clock, ts, d, key, num, skip, inter, intra, pcm = map(int, line.split())
        assert (clock, ts, d) == (scale, ticks, durations[i])
        assert key == (i == 0 or i in forced or age >= gop)
        if key:
            age = 0
        assert num == age % 16 and qp in range(12, 49, 6) and pcm == 0
        assert skip + inter + intra == (0 if key else w*h//256)
        age += 1
        packet = result.stdout[pos:pos+size]
        assert packet.startswith(START + (b"\x67\x42\xc0\x14" if key else b"\x41"))
        assert 0 < size-fill <= 192*(w*h//256) and size <= 37500
        assert 0 <= fill < size
        if fill:
            assert fill >= 6
            assert packet[-fill:] == START + b"\x0c" + b"\xff"*(fill-6) + b"\x80"
        assert START + b"\x0c" not in packet[:size-fill]
        pos += size
        packets.append(packet)
        recon.append(result.stdout[pos:pos+n])
        pos += n
        qps.append(qp)
        fills.append(fill)
        # Absolute integer timestamps are independent of the encoder's
        # incremental remainder and stay exact in Python.
        ticks += d
        total = points[-1][1] + size
        credit = bps//160 + ticks*bps//(8*scale) - total
        assert 0 <= credit <= bps//80, (i, credit)
        for start, prior in points:
            span = ticks - start
            if span >= 2*scale:
                error = abs((total-prior)*8*scale - bps*span)
                assert 1000*error <= 51*bps*span
        points.append((ticks, total))
    assert pos == len(result.stdout)
    return (packets, recon, None), qps, fills, [exe, "--measure", *cmd[2:]]


def check_rate(exe, root, verify, ffmpeg):
    retry = root/"retry.yuv"
    retry.write_bytes(Random(83).randbytes(24576))
    subprocess.run([exe, "--retry", retry], check=True, timeout=30)
    rng = Random(83)
    w, h = 48, 32
    # 2.4 s of continuous panning with two hard cuts, a requested
    # keyframe and non-integral byte allocations.
    frames = []
    for i in range(60):
        if i in (0, 19, 42):
            scene = rng.randbytes(w*h*3//2)
        frame = bytearray()
        for base, sub in ((0, 1), (w*h, 2), (w*h*5//4, 2)):
            stride = w//sub
            dx = (2*i//sub) % stride
            for j in range(h//sub):
                at = base+j*stride
                frame += scene[at+dx:at+stride] + scene[at:at+dx]
        frames.append(frame)
    durations = [3003, 4200]*30
    starts = 0
    for bps in (96003, 145007):
        stream, qps, fills, _ = exercise(exe, root/"frames", w, h, frames, bps,
                                          durations, 25, (37,))
        assert len(set(qps)) > 1 and sum(fills) > 0
        if ffmpeg:
            probe = subprocess.check_output([
                "ffprobe", "-v", "error", "-f", "h264", "-count_frames", "-show_entries",
                "stream=profile,level,width,height,nb_read_frames", "-of", "json", "-"],
                input=b"".join(stream[0]), timeout=30)
            info, = json.loads(probe)["streams"]
            assert info == dict(profile="Constrained Baseline", level=20, width=w,
                                height=h, nb_read_frames=str(len(frames))), info
        starts += verify(exe, root/"rate.mp4", stream, ffmpeg)
    # Full-frame reference changes leave little room for padding.
    noise = [rng.randbytes(w*h*3//2) for _ in range(50)]
    stream, qps, fills, _ = exercise(exe, root/"noise", w, h, noise, 175001,
                                      [3600]*50, 25)
    assert len(set(qps)) > 1 and sum(fills)*10 < sum(map(len, stream[0]))
    starts += verify(exe, root/"rate.mp4", stream, ffmpeg)
    # Maximum bitrate and both supported frame duration boundaries.
    stream, _, fills, _ = exercise(exe, root/"flat", 16, 16, [bytes([128])*384]*4,
                                    1500000, [1500, 9000, 9000, 1500], 4)
    assert max(fills) > 18000
    starts += verify(exe, root/"rate.mp4", stream, ffmpeg)
    # Three bytes beyond the credit cap need a six-byte empty filler NAL.
    stream, _, fills, _ = exercise(exe, root/"tiny", 16, 16, [bytes([128])*384]*2,
                                    64000, [1700, 1600], 5, scale=60000)
    assert fills == [0, 6]
    starts += verify(exe, root/"rate.mp4", stream, ffmpeg)
    print(f"Checked 176 paced pictures from {starts} IDRs, rolling rate, QP and filler.")
