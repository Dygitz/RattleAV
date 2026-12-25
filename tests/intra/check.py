"""Compare Y, Cb and Cr with a pinned FFmpeg decode and optionally the local decoder."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from inputs import failures, frame, samples, unsupported_plane


PIN = "7.1.6-0+deb13u1"
SNAPSHOT = Path(__file__).with_name("planes.json")


def decode(data):
    return subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-c:v", "h264", "-f", "h264", "-i", "-", "-pix_fmt", "yuv420p",
        "-frames:v", "1", "-threads", "1", "-f", "rawvideo", "-",
    ], input=data, timeout=15)


def planes(data, cols, rows):
    n = 256 * cols * rows
    if len(data) != n + n // 2:
        raise AssertionError(f"expected {n + n // 2} decoded bytes, got {len(data)}")
    return {"Y": data[:n], "Cb": data[n:n + n // 4], "Cr": data[n + n // 4:]}


def run(binary, path, local, refresh):
    if refresh:
        version = subprocess.check_output(["ffmpeg", "-version"], text=True).split()[2]
        if version != PIN:
            raise AssertionError(f"need ffmpeg {PIN}, got {version}")
    hashes = {}
    for name, cols, rows, blocks in samples():
        data = frame(cols, rows, blocks, slice_type=2 if name == "pcm" else 7)
        path.write_bytes(data)
        result = subprocess.run([binary, path], capture_output=True, check=True, timeout=10)
        actual = planes(result.stdout, cols, rows)
        expected = planes(decode(data), cols, rows) if local else actual
        for channel, original in expected.items():
            if actual[channel] != original:
                raise AssertionError(f"{name}: {channel} differs from FFmpeg")
        hashes[name] = {channel: sha256(value).hexdigest() for channel, value in expected.items()}

    if refresh:
        SNAPSHOT.write_text(json.dumps(hashes, indent=2) + "\n")
    if json.loads(SNAPSHOT.read_text()) != hashes:
        raise AssertionError("decoded planes differ from pinned reference")

    if local:
        # The first unsupported mode is a complete, reference-decodable image.
        planes(decode(unsupported_plane()), 2, 2)
    count = 0
    for name, data, code in failures():
        path.write_bytes(data)
        result = subprocess.run([binary, path], capture_output=True, timeout=10)
        allowed = (4, 5) if code is None else (code,)
        if result.stdout or result.returncode not in allowed:
            raise AssertionError((name, allowed, result.returncode, len(result.stdout)))
        count += 1
    print(f"Checked {len(hashes)} IDRs against pinned plane hashes"
          f"{' and local FFmpeg' if local else ''}. Rejected {count} inputs without pixels.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp) / "frame.h264",
            len(sys.argv) > 2, sys.argv[2:] == ["--refresh"])
