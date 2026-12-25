"""Test synthesis independently of container trimming and all timestamp edits."""
from hashlib import sha256
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


# Set before comparing PCM. See docs/synthesis.md.
MAX_ERROR = 2
MIN_SNR = 75.0


def make(seq, shape=0, left=1, right=None, ms=0, gain=180, negative=False, position=0):
    """Build one common-window element with a single scalefactor band."""
    short = seq == 2
    info = f"0{seq:02b}{shape}" + ("00011111111" if short else "0000010")

    def channel(book, common):
        # Huffman book 1 code 10000 is (+1,0,0,0). An intensity
        # position of zero copies the left coefficients at unit scale.
        data = f"{gain:08b}" + ("" if common else info)
        data += f"{book:04b}" + ("001" if short else "00001")
        pos = {0: "0", -4: "111000", 4: "111001"}
        data += (pos[position] if book > 13 else "0" if book else "") + "000"
        if book == 1:
            data += ("10001" if negative else "10000") * (8 if short else 1)
        return data

    if right is None:
        bits = "0000000" + channel(left, False)
    else:
        mask = {0: "00", 1: "011", 2: "10"}[ms]
        bits = "00100001" + info + mask + channel(left, True) + channel(right, True)
    bits += "111"
    bits += "0" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits)//8, "big")


def adts(payload, channels):
    size = len(payload) + 7
    # 48 kHz, AAC-LC, single raw_data_block, no CRC.
    return bytes([255, 241, 76, (channels << 6) | (size >> 11), size >> 3 & 255,
                  ((size & 7) << 5) | 31, 252]) + payload


def split(data):
    while data:
        assert data[:2] == b"\xff\xf1"
        size = ((data[3] & 3) << 11) | (data[4] << 3) | (data[5] >> 5)
        assert 7 < size <= len(data)
        yield data[7:size]
        data = data[size:]


def decode(exe, path, channels, packets, rate=48000, error=0):
    raw = bytearray(struct.pack("<BI", channels, rate))
    for p in packets:
        raw.extend(struct.pack("<H", len(p)) + p)
    path.write_bytes(raw + b"\0\0")
    r = subprocess.run([exe, path], capture_output=True, timeout=20)
    assert r.returncode == error, (error, r.returncode, r.stderr)
    if error:
        return
    windows = [tuple(map(int, line.split())) for line in r.stderr.splitlines()]
    assert len(windows) == len(packets) * channels
    assert len(r.stdout) == 2048 * channels * len(packets)
    return r.stdout, windows


def reference(data):
    return subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
        "-f", "aac", "-c:a", "aac", "-i", "-", "-f", "s16le", "-"],
        input=data, capture_output=True, check=True, timeout=20).stdout


def compare(name, pcm, ref):
    assert len(pcm) == len(ref)
    got = struct.unpack(f"<{len(pcm)//2}h", pcm)
    expected = struct.unpack(f"<{len(ref)//2}h", ref)
    diff = [a-b for a, b in zip(got, expected)]
    error = max(map(abs, diff))
    noise = sum(x*x for x in diff)
    signal = sum(x*x for x in expected)
    snr = math.inf if not noise else 10 * math.log10(signal / noise)
    print(f"{name}: {len(got)} samples, max error {error}, SNR {snr:.2f} dB")
    assert error <= MAX_ERROR and snr >= MIN_SNR, name
    return got


def noise(seq):
    # Two noise bands, all eight short windows share a single group.
    # Gain 160 minus 90, first delta +2 and then a zero scale delta.
    short = seq == 2
    info = f"0{seq:02b}0" + ("00101111111" if short else "0000100")
    section = "1101" + ("010" if short else "00010")
    bits = "0000000" + "10100000" + info + section + "1000000100" + "000111"
    bits += "0" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits)//8, "big")


def cases():
    seqs = [0, 1, 2, 2, 3, 1, 2, 3, 0]
    yield "mono", 1, [make(seq, i % 2) for i, seq in enumerate(seqs)]
    yield "noise", 1, [noise(seq) for seq in seqs]
    yield "silence", 2, [make(seq, 1, 0, 0) for seq in seqs]
    yield "left-only", 2, [make(seq, i % 2, 1, 0) for i, seq in enumerate(seqs)]
    yield "intensity", 2, [make(0, 0, 1, b, mask) for b in (14, 15) for mask in (0, 1)]
    yield "mid-side", 2, [make(0, 1, 1, b, mask) for b in (0, 1) for mask in (1, 2)]
    yield "saturate", 1, [make(0, 0, gain=208, negative=b) for b in (False, False, True, True)]
    yield "scaled", 2, [make(0, 0, 1, 15, position=i) for i in (-4, 4)]


def generated(exe, path):
    for name, channels, rate in (("impulses", 1, 48000), ("stereo", 2, 44100),
                                  ("right-only", 2, 32000)):
        signal = bytearray()
        for n in range(16384):
            if name == "impulses":
                signal.extend(struct.pack("<h", 28300 if n % 2051 == 960 else 0))
            else:
                left = 0 if name == "right-only" else round(13400*math.sin(2*math.pi*997*n/rate))
                right = round(10000*math.sin(2*math.pi*701*n/rate))
                signal.extend(struct.pack("<hh", left, right))
        encoded = subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "s16le", "-ar", str(rate),
            "-ac", str(channels), "-i", "-", "-c:a", "aac", "-aac_pns", "0", "-aac_tns", "0",
            "-aac_is", "0", "-aac_ms", "0" if name == "right-only" else "auto",
            "-b:a", "96k" if channels == 1 else "160k", "-f", "adts", "-"],
            input=signal, capture_output=True, check=True, timeout=20).stdout
        packets = list(split(encoded))
        pcm, windows = decode(exe, path, channels, packets, rate)
        got = compare(name, pcm, reference(encoded))
        if name == "right-only":
            assert not any(got[::2]) and any(got[1::2])


# SHA-256 over the complete independent s16le output of FFmpeg
# 7.1.6-0+deb13u1. For each one-count rounding difference also record the
# reference sample so that the check works without an installed FFmpeg.
PIN = {
    "noise": ("fcce32e617dbea71db9f669566eeef5d463a0f11290e9800cde982a948afa04a", {1569: 79}),
    "mono": ("d84bd9aaa192090a5de98e0191320c32dc204806d7c23e9b5f1933b731c82858", {4565: -7097}),
    "left-only": ("286d5b3e5a8558f383b8d0a75410e86119f633c8bf1c7fa693931540224469dd", {9130: -7097}),
    "silence": ("1c0273095382988333e2f2b5ae487cea460737ed9be65cbad9c5de537f95bf75", {}),
    "intensity": ("c13a2f685451cb88196b8fbbcbae9bdda3703e7084c4a496cdecb24946ee5a4f", {}),
    "mid-side": ("9935ea6006c9b5fa37861d135c4200bcb0f07ca6c546962cea4e75f46fd4552c", {}),
    "saturate": ("84caf7e8e637fe639fbc5e06d403a8ec692b9dec6ee30a3ec443ebe797456764",
                 {649: -23036, 2811: -1810, 2820: 1810}),
    "scaled": ("ea6d81455503f7fe7e2d70254f16485195bb5b5d72c8e070540270d18812bde1", {}),
}


def pinned(exe, path, live):
    for name, channels, packets in cases():
        pcm, windows = decode(exe, path, channels, packets)
        digest, values = PIN[name]
        expected = bytearray(pcm)
        for i, sample in values.items():
            struct.pack_into("<h", expected, i*2, sample)
        assert sha256(expected).hexdigest() == digest, name
        samples = compare(name, pcm, expected)
        if name == "mono":
            assert {s for s, _ in windows} == {0, 1, 2, 3}
            assert {k for _, k in windows} == {0, 1}
        if name == "silence":
            assert not any(samples)
        if name == "left-only":
            assert not any(samples[1::2]) and any(samples[::2])
        if name == "saturate":
            assert min(samples) == -32768 and max(samples) == 32767
        if live:
            data = b"".join(adts(packet, channels) for packet in packets)
            compare(name + " (local FFmpeg)", pcm, reference(data))


def transitions(exe, path):
    # Reach each state from an initial long window. After a rejection the
    # driver feeds the decoder a second frame and checks that it stays failed.
    prefixes = [[0], [1], [1, 2], [1, 2, 3]]
    valid = [{0, 1}, {2, 3}, {2, 3}, {0, 1}]
    for prev, seqs in enumerate(prefixes):
        for nxt in range(4):
            decode(exe, path, 1, [make(s) for s in seqs+[nxt]], error=0 if nxt in valid[prev] else 4)
    # Maximum global gains make the reconstructed L=M+S exceed the
    # allowed intermediate range. Do not wrap or clip the spectrum.
    decode(exe, path, 2, [make(0, 0, 1, 1, ms=1, gain=255)], error=5)
    print("Checked all 16 window transitions and rejected out-of-range stereo reconstruction.")


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"blocks"
        pinned(exe, path, len(sys.argv) > 2)
        transitions(exe, path)
        if len(sys.argv) > 2:
            generated(exe, path)
