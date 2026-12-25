"""Read CAVLC blocks independently and compare with the encoder's input."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cavlc.check import TOKENS, ZEROS, CHROMA, RUN, vectors, encode


def read_block(bitstring, size, nc):
    """Return 16 scan slots (including any reserved DC) and consumed bit count."""
    cursor = 0

    def take(n):
        nonlocal cursor
        end = cursor + n
        if end > len(bitstring):
            raise ValueError("truncated residual")
        word = bitstring[cursor:end]
        cursor = end
        return int(word, 2) if word else 0

    def symbol(row):
        for i, word in enumerate(row):
            if bitstring.startswith(word, cursor):
                take(len(word))
                return i
        raise ValueError("invalid VLC")

    if size == 4:
        token = symbol(TOKENS[3])
    elif nc < 8:
        token = symbol(TOKENS[(nc >= 2) + (nc >= 4)])
    else:
        word = take(6)
        token = 0 if word == 3 else word + 4
    n, trailing = divmod(token, 4)
    if trailing > n or n > size:
        raise ValueError("invalid token")
    if not n:
        return [0]*16, cursor
    values = [1 - 2*take(1) for _ in range(trailing)]
    suffix = int(n > 10 and trailing < 3)
    for i in range(trailing, n):
        prefix = 0
        while not take(1):
            prefix += 1
            if prefix > 15:
                raise ValueError("level outside Baseline")
        if prefix == 15:
            code = (15 << max(suffix, 1)) + take(12)
        elif prefix == 14 and not suffix:
            code = 14 + take(4)
        else:
            code = (prefix << suffix) + take(suffix)
        if i == trailing and trailing < 3:
            code += 2
        value = code//2 + 1
        values.append(-value if code % 2 else value)
        suffix = max(suffix, 1)
        if suffix < 6 and value > (3 << (suffix-1)):
            suffix += 1
    zeros = 0 if n == size else symbol((CHROMA if size == 4 else ZEROS)[n-1])
    runs = []
    for _ in range(n-1):
        run = symbol(RUN[min(zeros, 7)-1]) if zeros else 0
        if run > zeros:
            raise ValueError("invalid run")
        runs.append(run)
        zeros -= run
    runs.append(zeros)
    # Rebuild in increasing scan order rather than using a reverse cursor.
    scan = [0] if size == 15 else []
    for run, v in zip(reversed(runs), reversed(values)):
        scan.extend([0] * run)
        scan.append(v)
    if len(scan) > (4 if size == 4 else 16):
        raise ValueError("too many coefficients")
    return scan + [0]*(16 - len(scan)), cursor


def check(exe):
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "levels"
        for i, (scan, nc) in enumerate(vectors(), 1):
            size = len(scan)
            expected = [0]*(size == 15) + scan + [0]*(12 if size == 4 else 0)
            pad = i % 8
            path.write_bytes(struct.pack(">BBB16i", size, nc, pad, *expected))
            output = subprocess.check_output([exe, path], timeout=10)
            count, end = struct.unpack(">BH", output[:3])
            bits = "".join(f"{v:08b}" for v in output[3:])
            assert bits[:pad] == "1"*pad and bits[end:] == "1" + "0"*(len(bits)-end-1)
            assert count == sum(x != 0 for x in scan) and 0 < end - pad <= 638
            assert read_block(bits[pad:], size, nc) == (expected, end - pad), (size, nc, scan)
            assert bits[pad:end] == encode(scan, nc), (size, nc, scan)
        invalid = [(4, 1, []), (8, 0, []), (16, 17, []), (0, 0, []),
                   (17, 0, []), (15, 0, [1]), (4, 0, [0, 0, 0, 0, -1])]
        for x in (-2065, 2065, -2147483648, 2147483647):
            invalid.append((16, 0, [x]))
        for size, nc, scan in invalid:
            path.write_bytes(struct.pack(">BBB16i", size, nc, 0, *(scan + [0]*(16-len(scan)))))
            p = subprocess.run([exe, path], capture_output=True, timeout=10)
            assert p.returncode == 4 and not p.stdout, (p, scan)
    print(f"Both readers agreed on {i} CAVLC blocks. Rejected {len(invalid)} invalid blocks.")


if __name__ == "__main__":
    check(sys.argv[1])
