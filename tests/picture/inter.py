"""Motion-only Baseline samples. Pin every output byte against FFmpeg."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from access_units.check import movie, prefix
from avc.check import record
from intra.inputs import START, frame, nal, pattern, se, ue


def p_slice(body, number=1):
    # P slice, no reference overrides, list changes, adaptive marking or filtering.
    header = ue(0) + ue(5) + ue(0) + f"{number:04b}" + "000" + se(0) + ue(1)
    return nal(1, header + body)[4:]


def part(kind, vectors, subs=(), skip=0):
    return (ue(skip) + ue(kind) + "".join(map(ue, subs)) +
            "".join(se(x) + se(y) for x, y in vectors) + ue(0))


def source(cols, rows):
    # I_PCM keeps the reference fully specified, including the coded borders.
    units = frame(cols, rows, [pattern(i+1) for i in range(cols*rows)])
    _, sps, pps, idr = units.split(START)
    return record(sps, pps=(pps,)), idr, units


def cases():
    # Every chroma eighth-pixel phase also exercises a luma quarter-pixel
    # phase. Alternate signs and include vectors entirely outside the picture.
    offsets = [(x, y) for x in range(-4, 4) for y in range(-4, 4)]
    offsets += [(-70, 67), (69, -66), (-127, -123), (127, 125)]
    yield "phases", 1, 1, [part(0, [v]) for v in offsets]

    # Use all sub_mb_types in both P_8x8 and P_8x8ref0. Mixed shapes make
    # the top-right neighbor unavailable in some internal partitions.
    m = [(1, 2), (-3, 1), (4, -5), (-2, -2), (7, 0),
         (0, 7), (2, -1), (0, -3), (-1, 0)]
    a = part(0, [(5, 7)])
    b = part(1, [(2, -4), (1, 3)])
    c = part(2, [(-3, 2), (4, -2)])
    d = part(3, m, (0, 1, 2, 3))
    e = part(4, m, (3, 2, 1, 0))
    yield "partitions", 3, 2, [
        a+b+c+d+e+a,
        d+e+d+e+b+c,
        a+b+c+d+ue(2),                  # median skip and a clipped right edge
        part(0, [(1, 2)], skip=4)+ue(1),
        a+part(0, [(0, 0)], skip=2)+ue(2),
        ue(6),                          # all skipped
    ]


def sequences():
    for name, cols, rows, bodies in cases():
        config, idr, header = source(cols, rows)
        samples = []
        # Restart the reference before each vector case. Each second P
        # picture must reproduce its immediate predecessor via P_Skip.
        raw = bytearray()
        for body in bodies:
            p = p_slice(body)
            repeat = p_slice(ue(cols * rows), 2)
            samples.extend(map(prefix, (idr, p, repeat)))
            raw.extend(header + START + p + START + repeat)
        mp4 = movie(*samples, config=config, sync=range(1, len(samples)+1, 3))
        yield name, mp4, raw, cols*rows*384, len(samples)


def decode(data):
    return subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-f", "h264", "-i", "-", "-fps_mode", "passthrough", "-threads", "1",
        "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"
    ], input=data, timeout=30)


# FFmpeg 7.1.6-0+deb13u1, raw YUV420P output in display order.
PIN = {
    "phases": "389badf7319f6cac2e0b8901b48fa5aa7081f9879861f6b5fad61e7d1f7ba07f",
    "partitions": "52cc291552b385fecaf256c84caa42ddccac7516379e00daf3c4aa989a6a483c",
}


def special(exe, path, reference):
    for name, mp4, raw, size, count in sequences():
        path.write_bytes(mp4)
        pixels = subprocess.check_output([exe, path], timeout=30)
        assert len(pixels) == size * count
        for i in range(1, count, 3):
            assert pixels[i*size:(i+1)*size] == pixels[(i+1)*size:(i+2)*size]
        assert sha256(pixels).hexdigest() == PIN[name], name
        if reference:
            assert pixels == decode(raw), name
        print(f"{name}: {count} pictures matched the pinned FFmpeg output.")
    config, idr, _ = source(1, 1)
    skip = prefix(p_slice(ue(1)))
    path.write_bytes(movie(prefix(idr), skip, config=config))
    missing = subprocess.run([exe, path, "seek"], capture_output=True, timeout=10)
    assert missing.returncode == 1 and not missing.stdout
    for body in [ue(2), ue(0)+ue(3)+ue(4), ue(0)+ue(0)+se(1),
                 part(0, [(8192, 0)]), part(0, [(0, -2049)])]:
        path.write_bytes(movie(prefix(idr), prefix(p_slice(body)), config=config))
        r = subprocess.run([exe, path], capture_output=True, timeout=10)
        assert r.returncode == 1 and len(r.stdout) == 384, (body, r.returncode)
