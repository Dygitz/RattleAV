"""Compare VLC consumption and signed tuples with independent reference facts."""
from hashlib import sha256
from math import copysign, cos, pi, sin
from pathlib import Path
import struct
import subprocess
import tempfile


# Number of leaves by depth, starting at depth one. No symbol lookup here.
COUNTS = (
    (1, 0, 1, 3, 2, 4, 3, 5, 4, 6, 6, 6, 5, 8, 4, 7, 3, 7, 46),
    (1, 0, 0, 0, 8, 0, 24, 0, 24, 8, 16),
    (0, 0, 1, 1, 7, 24, 15, 19, 14),
    (1, 0, 0, 4, 2, 6, 3, 5, 15, 15, 8, 9, 3, 3, 5, 2),
    (0, 0, 0, 10, 6, 0, 9, 21, 8, 14, 11, 2),
    (1, 0, 0, 4, 4, 0, 4, 12, 12, 12, 18, 10, 4),
    (0, 0, 0, 9, 0, 16, 13, 8, 23, 8, 4),
    (1, 0, 2, 1, 0, 4, 5, 10, 14, 15, 8, 4),
    (0, 0, 1, 5, 7, 10, 14, 15, 8, 4),
    (1, 0, 2, 1, 0, 4, 3, 8, 11, 20, 31, 38, 32, 14, 4),
    (0, 0, 0, 3, 8, 14, 17, 25, 31, 41, 22, 8),
    (0, 0, 0, 2, 6, 7, 16, 59, 55, 95, 43, 6),
)
# Reference output in codeword order. See docs/books.md for its derivation.
REFERENCE = "5f1e170f3b5c6da8702ce24242206a55750392d6ee0486c79466ab3c6cab42cf"


def canonical():
    for book, counts in enumerate(COUNTS):
        prefixes = [""]
        for leaves in counts:
            children = [p + bit for p in prefixes for bit in "01"]
            for word in children[:leaves]:
                if book in (0, 1, 2, 5, 6):
                    yield book, word
                elif book == 11:
                    # A lone 16 and a pair of 16s both see zero escape suffixes.
                    for signs in ("00", "10"):
                        yield book, word + signs + "0"*10
                else:
                    for signs in ("0000", "0101", "1010", "1111"):
                        yield book, word + signs
            prefixes = children[leaves:]
        assert not prefixes


def record(book, word):
    # Right alignment forces a truncated read to hit EOF.
    return bytes((book, 64-len(word))) + int("0"+word, 2).to_bytes(8, "big")


def packet(book, delta, tuples):
    # One 44.1 kHz mono element, gain 120, sine window, four coded lines.
    window = "0000" + f"{1:06b}" + "0"  # one band, no prediction
    section = f"{book:04b}" + f"{1:05b}"
    data = "0"*7 + f"{120:08b}" + window + section + delta + "000" + tuples + "111"
    data += "0" * (-len(data) % 8)
    size = 7 + len(data)//8
    adts = "1"*12 + "0001" + "01" + "0100" + "0" + "001" + "0000"
    adts += f"{size:013b}" + "1"*11 + "00"
    return int(adts + data, 2).to_bytes(size, "big")


def compare_ffmpeg(output):
    # Put each Rattle result through the analytical four-line transform.
    # FFmpeg sees the original prefix and independently computes the PCM.
    raw = bytearray()
    vectors = []
    silent = packet(1, "0", "0")
    for (book, word), result in zip(canonical(), output.splitlines()):
        bits, *q = map(int, result.split())
        word = word[:bits]
        if book == 0:
            raw += packet(1, word, "10000")  # book 1 tuple (+1, 0, 0, 0)
            delta, q = q[0], [1, 0, 0, 0]
        else:
            delta = 0
            if book >= 5:
                word *= 2
                q = q[:2]*2
            raw += packet(book, "0", word)
        # Flush the overlap before the next vector.
        raw += silent
        gain = 2**((120 + delta - 100)/4) / (1024*32768)
        vectors.append([gain*copysign(abs(x)**(4/3), x) for x in q])
    pcm = subprocess.check_output([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "aac", "-i", "-",
        "-f", "f32le", "-"], input=raw, timeout=30)
    assert len(pcm) == len(vectors)*2048*4
    basis = [[cos(pi/1024 * (i+512.5) * (k+0.5)) * sin(pi/2048 * (i+0.5))
              for k in range(4)] for i in range(2048)]
    for index, (a, b, c, d) in enumerate(vectors):
        samples = struct.unpack_from("<2048f", pcm, index*8192)
        tolerance = 2e-6 * max(abs(a), abs(b), abs(c), abs(d))
        for sample, (w, x, y, z) in zip(samples, basis):
            assert abs(sample - (a*w + b*x + c*y + d*z)) <= tolerance, index
    print(f"FFmpeg matched the four-line transform on {len(vectors)} AAC vectors.")


def check(exe, fixtures=False):
    def run(records):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "codes"
            path.write_bytes(b"".join(records))
            return subprocess.check_output([exe, "--books", path], timeout=20)

    output = run(record(book, word) for book, word in canonical())
    assert len(output.splitlines()) == 3535
    assert sha256(output).hexdigest() == REFERENCE
    if fixtures:
        compare_ffmpeg(output)
    # Both signs precede two different escapes. Try every legal escape length
    # at its upper boundary, then truncate the longest example at every bit.
    double = "00100" + "10"
    cases = [double + "1"*n + "0" + "1"*(4+n) + "00011" for n in range(9)]
    result = run(record(11, word) for word in cases).decode().splitlines()
    assert result == [f"{len(word)} {1-2**(5+n)} 19 0 0" for n, word in enumerate(cases)]
    bad = [record(11, cases[-1][:n]) for n in range(len(cases[-1]))]
    bad += [record(11, double + "1"*9 + "0"*20), record(12, "0"), record(0, "1"*18)]
    assert run(bad) == b"invalid\n"*len(bad)
    print(f"Checked 3535 AAC Huffman vectors, 9 escape pairs and {len(bad)} invalid codes.")
