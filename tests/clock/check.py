"""Compare absolute boundaries with exact rational arithmetic, including long runs."""
from pathlib import Path
import subprocess
import sys


def check(exe, movie, video, rate, delay, base, step, count, frames):
    args = (movie, video, rate, delay, base, step, count, frames)
    lines = subprocess.check_output([exe, *map(str, args)], timeout=45).splitlines()
    assert len(lines) == count
    den = video*movie

    def tick(n):
        return (delay*video + (base+n*step)*movie)*rate

    def rounded(t):
        q, rem = divmod(t, den)
        return q + (2*rem >= den)

    first = rounded(tick(0))
    total = 0
    for i, row in enumerate(lines):
        start, end, a, b, rest = map(int, row.split())
        assert start == first+total and end >= start
        assert start == rounded(tick(i)) and end == rounded(tick(i+1))
        assert (a, b) == (min(start, frames), min(end, frames))
        assert b-a+rest == end-start
        total += end-start
        assert abs(total*den - (i+1)*step*movie*rate) < den
    return count


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    mx = 2**64-1
    total = sum(check(exe, *case) for case in [
        (1000, 30000, 48000, 7, 0, 1001, 100000, 159873023),
        (1001, 24000, 44100, 1234, 0, 1001, 30000, mx),
        (997, 60000, 32000, 1, 60000*86400*365, 1001, 512, mx),
        (1000, 96000, 48000, 0, 0, 1, 1024, 300),
        (2**32-1, 2**32-3, 96000, mx, mx-1024, 1, 1024, mx),
        (1, 1, 48000, mx, mx-10, 1, 10, mx),
    ])
    print(f"Checked {total} absolute intervals and cumulative rounding error.")
