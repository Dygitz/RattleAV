"""Exercise motion on noise and moving photo crops, then decode every IDR suffix."""
import csv
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

from photos import crops

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tests"))
from timed.check import encode, shift, verify


def cases():
    rng = Random(8282)
    for w, h in [(16, 128), (128, 16), (80, 48), (48, 80), (112, 112)]:
        size = w*h*3//2
        frames = [rng.randbytes(size)]
        for i in range(1, 10):
            dx, dy = (rng.choice([-4, -2, 0, 2, 4]) for _ in range(2))
            frame = bytearray(shift(frames[-1], w, h, dx, dy))
            if i % 2:
                for _ in range(size//10):
                    frame[rng.randrange(size)] = rng.randrange(256)
            frames.append(bytes(frame))
        for q in (12, 20, 24, 37, 48):
            yield "noise", w, h, q, 8, frames, (6,)

    frames = []
    for _, w, h, pic in crops():
        frames.extend([pic, pic, shift(pic, w, h, 4, -4), shift(pic, w, h, 2, -2)])
    for q in (12, 16, 24, 31, 42, 48):
        yield "photos", 128, 128, q, 7, frames, ()


def main(exe, root):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["input", "width", "height", "qp", "pictures", "idrs", "bytes",
                     "skip", "inter", "intra", "pcm"])
    for name, w, h, qp, gop, frames, force in cases():
        result = encode(exe, root/"test.yuv", w, h, qp, gop, frames, force)
        starts = verify(exe, root/"test.mp4", result, True)
        packets, _, counts = result
        totals = [sum(c) for c in zip(*counts)]
        assert sum(totals) == (len(frames)-starts)*w*h//256
        writer.writerow([name, w, h, qp, len(frames), starts, sum(map(len, packets)), *totals])


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        main(Path(sys.argv[1]).resolve(), Path(folder))
