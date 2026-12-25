"""Check spectral lines, grouped-window ordering and MP4 packet handoff."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import books

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from writer.inputs import asc, box, entry, esds, header, stream


def mp4(samples, config):
    sizes = [len(x) for x in samples]
    offsets = [8 + sum(sizes[:i]) for i in range(len(sizes))]
    desc = entry(b"mp4a", box(b"esds", esds(config)))
    return box(b"mdat", b"".join(samples)) + header(
        stream(2, offsets, sizes, audio=True, description=desc))


def pack(bits):
    bits += "0" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits)//8, "big")


def inspect(exe, path, error=None):
    r = subprocess.run([exe, path], capture_output=True, text=True, timeout=20)
    assert (r.returncode, r.stderr.strip()) == (int(bool(error)), error or ""), (
        r.returncode, r.stderr, r.stdout[-100:])
    packets, channels = [], []
    for line in r.stdout.splitlines():
        name, body = line.split(" ", 1)
        if name == "lines":
            values = json.loads(body)
            assert len(values) == 1024 and all(-8191 <= v <= 8191 for v in values)
            channels[-1]["lines"] = values
            continue
        fields = tuple(map(int, body.split()))
        if name == "packet":
            packets.append(fields)
        elif name == "window":
            channels.append(dict(window=fields, bands=[]))
        elif name == "band":
            channels[-1]["bands"].append(fields)
        else:
            assert name == "config"
            config = fields
    if not error:
        assert len(channels) == len(packets)*config[1]
        return config, packets, channels
    return packets


def synthetic(exe, path):
    # Three groups (2, 3, 3 windows). Each group shares two bands, each
    # band contains one signed quad per window. Codewords from book 1.
    words = ["10000", "10001", "10010", "10011"]
    quads = [[1, 0, 0, 0], [-1, 0, 0, 0], [0, 0, 0, -1], [0, 1, 0, 0]]
    sce = "0000000"
    gain = "01100100"
    lead = sce + gain
    short = "0101" + "0010" + "1011011"
    block = lead + short + "0001010"*3 + "1010" + "0"*5 + "000"
    pos = 0
    for length in (2, 3, 3):
        for band in range(2):
            for j in range(pos, pos+length):
                block += words[(j+band) % 4]
        pos += length
    grouped = pack(block + "111")
    long = "00000000000"
    silent = pack(lead + long + "000111")
    path.write_bytes(mp4([silent, grouped], asc()))
    config, packets, (a, b) = inspect(exe, path)
    assert config == (44100, 1, 1024)
    assert packets == [(0, 0, 1, 8, len(silent)), (1, 1, 1, 8+len(silent), len(grouped))]
    assert a == dict(window=(0, 0), bands=[], lines=[0]*1024)
    assert b["window"] == (2, 1)
    assert b["bands"] == [(i, i+4, 1, 101, 0) for w in range(8) for i in (128*w, 128*w+4)]
    for j in range(8):
        expect = quads[j % 4] + quads[(j+1) % 4] + [0]*120
        assert b["lines"][128*j:128*(j+1)] == expect

    # One common-window CPE. Only band zero has an explicit stereo mask.
    cpe = "00100001" + "00000000100"
    left = gain + "000100010" + "00" + "000" + words[0] + words[1]
    right = gain + "111100001111000001" + "1000" + "000"
    path.write_bytes(mp4([pack(cpe + "0110" + left + right + "111")], asc(3, 2)))
    config, _, (a, b) = inspect(exe, path)
    assert config == (48000, 2, 1024)
    assert a["lines"] == quads[0]+quads[1]+[0]*1016
    assert b["bands"] == [(0, 4, 15, -1, 1), (4, 8, 14, -1, 0)]
    assert b["lines"] == [0]*1024

    # Exact section escape multiple, and the last band of both long tables.
    for rate, bands in [(3, 31), (4, 49), (5, 51)]:
        bits = lead + "0000" + f"{bands:06b}0" + "000011111" + f"{bands-31:05b}000111"
        path.write_bytes(mp4([pack(bits)], asc(rate)))
        _, _, (a,) = inspect(exe, path)
        assert len(a["bands"]) == bands
        assert a["bands"][-1][1] == (384 if bands == 31 else 1024)

    def reject(packet, reason="Malformed", config=asc()):
        path.write_bytes(mp4([packet], config))
        assert not inspect(exe, path, reason)

    for end in range(1, len(grouped)):
        reject(grouped[:end])
    for bad in [silent+b"\0", grouped[:-1]+bytes([grouped[-1]|1]), bytes(769), pack("111"),
                pack(lead + "1000"), pack(lead + "010011110000000"),
                pack(lead + "00001100100"), pack(lead + short + "0001000"),
                pack(lead + short + "0001011"), pack(lead + short + "1100010"),
                pack(lead + short + "1111010"), pack(lead + long + "000" + lead),
                pack(sce + "11111111" + "00000000010" + "00010000110100000111")]:
        reject(bad)
    reject(pack(lead + short + "1101010"))
    for flags in ("100", "010", "001"):
        reject(pack(lead + long + flags + "111"), "Unsupported")
    for bits in [lead + long[:-1] + "1",
                 "110000111010000111", "010", "011", "100", "101"]:
        reject(pack(bits), "Unsupported")
    for cfg in (asc(6), asc(4, flags=4), asc(4, 3)):
        reject(silent, "Unsupported", cfg)
    reject(silent, config=asc(4, 2))
    reject(pack(cpe+"11"), config=asc(4, 2))
    reject(pack(cpe+"10"+left+right+"111"), "Unsupported", asc(4, 2))
    path.write_bytes(mp4([silent, grouped[:-1], silent], asc()))
    assert len(inspect(exe, path, "Malformed")) == 1
    print("AAC band order, line values, stereo, truncations and failed cursor checks passed.")


def generated(exe, path):
    total = 0
    for hz in (32000, 44100, 48000):
        for count in (1, 2):
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
                            "-i", f"sine=frequency=831:sample_rate={hz}:duration=0.3",
                            "-ac", str(count), "-c:a", "aac", "-aac_tns", "0",
                            "-aac_pns", "0", "-aac_is", "0", path], check=True, timeout=20)
            cfg, packets, channels = inspect(exe, path)
            assert cfg == (hz, count, 1024)
            assert any(any(ch["lines"]) for ch in channels)
            fields = ("dts", "pts", "duration", "pos", "size")
            oracle = subprocess.check_output(["ffprobe", "-v", "error", "-show_packets",
                "-show_entries", "packet="+",".join(fields), "-of", "json", path], timeout=20)
            assert packets == [tuple(int(p[k]) for k in fields)
                               for p in json.loads(oracle)["packets"]]
            total += len(packets)
    print(f"{total} AAC packet positions, sizes and timestamps matched ffprobe.")


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/"sample.mp4"
        synthetic(exe, path)
        if len(sys.argv) > 2:
            generated(exe, path)
        books.check(exe, len(sys.argv) > 2)
