"""Exercise the AVC reader against original synthetic headers and optional FFmpeg files."""

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from movie_cases import box, movie
from sample_cases import check, entry, video


def ue(value):
    digits = f"{value + 1:b}"
    return "0" * (len(digits) - 1) + digits


def escape(rbsp):
    nal = bytearray()
    for byte in rbsp:
        if byte <= 3 and nal.endswith(bytes(2)):
            nal.append(3)
        nal.append(byte)
    return bytes(nal)


def pack(bits):
    bits += "0" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits) // 8, "big")


def sequence(profile=66, flags=0, *, columns=10, rows=6, fields=False, crop=None,
             chroma=1, depth=0, scaling=False, poc=0, vui="0", stop="1", ident=0, refs=1):
    bits = ue(ident)
    if profile == 100:
        bits += ue(chroma) + ue(depth) + ue(depth) + "0"
        if scaling:
            # A delta of -8 ends the first list, then 64 unchanged entries in list 6.
            bits += "11" + ue(16) + "00000" + "1" + ue(0) * 64 + "0"
        else:
            bits += "0"
    bits += ue(0) + ue(poc)
    if poc == 0:
        bits += ue(0)
    elif poc == 1:
        bits += "0" + ue(0) * 2 + ue(2) + ue(1) + ue(2)
    bits += ue(refs) + "0" + ue(columns - 1) + ue(rows - 1)
    bits += ("00" if fields else "1") + "1"
    bits += "0" if crop is None else "1" + "".join(map(ue, crop))
    return bytes([0x67, profile, flags, 31]) + escape(pack(bits + vui + stop))


def picture(mode=None, ext="", ident=0):
    bits = ue(ident) + ue(0) + "00"
    if mode is None:
        bits += ue(0)
    else:
        args = {
            0: ue(0) * 2,
            1: "",
            2: ue(0) + ue(1),
            3: "0" + ue(0),
            4: "0" + ue(0),
            5: "0" + ue(0),
            6: ue(2) + "010",
        }
        bits += ue(1) + ue(mode) + args[mode]
    bits += ue(0) * 2 + "000" + ue(0) * 3 + "100" + ext + "1"
    return b"\x68" + escape(pack(bits))


def prefixed(nal):
    return struct.pack(">H", len(nal)) + nal


def record(sps, *, pps=(picture(),), length=255, extra=b""):
    return (b"\x01" + sps[1:4] + bytes([length, 225]) + prefixed(sps)
            + bytes([len(pps)]) + b"".join(map(prefixed, pps)) + extra)


def synthetic(exe, folder):
    plain = sequence()
    high = sequence(100, crop=(0, 0, 0, 3), scaling=True)
    base = record(plain)
    ext = bytes.fromhex("fd f8 f8 00")
    hrd = ue(0) + "0" * 8 + ue(0) * 2 + "1" + "0" * 20
    vui = "1" + "0000" + "1" + f"{1:032b}{50:032b}" + "11" + hrd + "0000"
    cases = [
        ("baseline", base, "160 96 31 Baseline"),
        ("constrained", record(sequence(flags=64), length=252), "160 96 31 Constrained Baseline"),
        ("main", record(sequence(77, poc=2), length=253), "160 96 31 Main"),
        ("high", record(high, extra=ext), "160 90 31 High"),
        ("high-without-extension", record(high), "160 90 31 High"),
        ("interlaced", record(sequence(77, poc=1, fields=True, columns=3, rows=2,
                                        crop=(1, 3, 2, 1))), "40 52 31 Main"),
        ("vui-hrd", record(sequence(77, vui=vui)), "160 96 31 Main"),
        ("profile", record(sequence(110)), "Unsupported"),
        ("chroma", record(sequence(100, chroma=2)), "Unsupported"),
        ("depth", record(sequence(100, depth=2)), "Unsupported"),
        ("multiple-sps", base[:5] + b"\xe2" + prefixed(plain) + base[6:], "Unsupported"),
        ("too-wide", record(sequence(columns=2**28)), "Unsupported"),
        ("too-tall", record(sequence(rows=2**27, fields=True)), "Unsupported"),
        ("zero-width", record(sequence(crop=(50, 30, 0, 0))), "Malformed"),
        ("overcrop", record(sequence(crop=(0, 0, 48, 1))), "Malformed"),
        ("wide-crop", record(sequence(crop=(2**31, 2**31, 0, 0))), "Malformed"),
        ("invalid-poc", record(sequence(poc=3)), "Malformed"),
        ("unknown-id", record(sequence(ident=1)), "Malformed"),
        ("no-stop", record(sequence(stop="0")), "Malformed"),
        ("truncated-vui", record(sequence(vui="111")), "Malformed"),
        ("unexpected-bytes", base + b"\x01", "Malformed"),
        ("short-ext", record(high, extra=ext[:-1]), "Malformed"),
        ("no-sps", base[:5] + b"\xe0", "Malformed"),
        ("no-pps", record(plain, pps=()), "Malformed"),
        ("empty-pps", record(plain, pps=(b"",)), "Malformed"),
        ("short-pps", record(plain, pps=(picture()[:-1],)), "Malformed"),
        ("two-pps", record(plain, pps=(picture(), picture(ident=1))), "160 96 31 Baseline"),
        ("pps-matrix", record(high, pps=(picture(ext="11" + "0" * 8 + ue(0)),)), "160 90 31 High"),
        ("wrong-pps-type", record(plain, pps=(plain,)), "Malformed"),
        ("wrong-sps-type", record(b"\x68" + plain[1:]), "Malformed"),
        ("forbidden-bit", record(b"\xe7" + plain[1:]), "Malformed"),
        ("profile-mismatch", base[:1] + b"\x4d" + base[2:], "Malformed"),
        ("length-three", record(plain, length=254), "Malformed"),
        ("oversize-sps", base[:6] + b"\xff\xff" + base[8:], "Malformed"),
        ("dangling-escape", record(plain + b"\x00\x00\x03"), "Malformed"),
        ("bad-escape", record(plain + b"\x00\x00\x03\x04"), "Malformed"),
        ("start-code", record(plain + b"\x00\x00\x01"), "Malformed"),
        ("unterminated-code", record(plain[:4] + escape(bytes(5))), "Malformed"),
    ]
    for mode in range(7):
        cases.append((f"groups-{mode}", record(plain, pps=(picture(mode),)), "160 96 31 Baseline"))
    # A short declared record must never consume the bytes of the next box.
    cases.extend((f"prefix-{n}", base[:n], "Malformed") for n in range(1, len(base)))
    cases.extend((f"short-sps-{n}", record(plain[:n]), "Malformed") for n in range(4, len(plain)))
    for name, config, expected in cases:
        children = box(b"avcC", config) + box(b"free", base)
        path = folder / name
        path.write_bytes(movie(video(entry(b"avc1", children))))
        check(exe, path, int(expected in ("Malformed", "Unsupported")), expected)
    print(f"{len(cases)} synthetic AVC cases passed.")


def compare(exe, path):
    result = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
        "stream=width,height,level,profile", "-of", "json", path,
    ])
    values = json.loads(result)["streams"]
    if not values:
        raise AssertionError(f"{path}: missing reference stream")
    expected = "\n".join("{width} {height} {level} {profile}".format(**v) for v in values)
    check(exe, path, 0, expected)


def generated(exe, fixtures, folder):
    for name in ("video-front", "video-end", "pair-front", "pair-end", "audio-first"):
        compare(exe, fixtures / (name + ".mp4"))
    for profile, size in (("high", "160x96"), ("baseline", "162x90"), ("main", "320x240")):
        path = folder / (profile + ".mp4")
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"color=black:s={size}",
            "-frames:v", "2", "-c:v", "libx264", "-threads:v", "1", "-profile:v", profile,
            "-pix_fmt", "yuv420p", path,
        ], check=True)
        compare(exe, path)
    print("Eight AVC streams matched ffprobe on profile, level, width and height.")


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as directory:
        synthetic(binary, Path(directory))
        if len(sys.argv) > 2:
            generated(binary, Path(sys.argv[2]), Path(directory))
