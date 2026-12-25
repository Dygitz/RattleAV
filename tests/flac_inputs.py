"""Small, exact FLAC test vectors. Signed samples are ordinary 16-bit test data."""
from struct import pack


def crc(data, width, poly):
    # Polynomial long division with width zero bits appended.
    remainder = 0
    for byte in data + bytes(width // 8):
        for bit in range(7, -1, -1):
            remainder = (remainder << 1) | ((byte >> bit) & 1)
            if remainder >> width:
                remainder ^= (1 << width) | poly
    return remainder.to_bytes(width // 8, "big")


def stream(total, channels=1, rate=48000, block=16, depth=16, sizes=(0, 0), extra=b""):
    packed = rate << 44 | (channels - 1) << 41 | (depth - 1) << 36 | total
    info = (pack(">HH", block, block) + b"".join(n.to_bytes(3, "big") for n in sizes)
            + pack(">Q", packed) + bytes(16))
    return b"fLaC" + bytes([0 if extra else 128, 0, 0, 34]) + info + extra


def frame(n, payload, number=0, fmt=8, rate_code=0, rate_bytes=b"", block_code=None):
    code = block_code if block_code is not None else (6 if n <= 256 else 7)
    field = {6: 1, 7: 2}.get(code, 0)
    seq = chr(number).encode() if isinstance(number, int) else number
    header = bytes([255, 248, code * 16 + rate_code, fmt]) + seq
    if field:
        header += (n - 1).to_bytes(field, "big")
    header += rate_bytes
    body = header + crc(header, 8, 7) + payload
    return body + crc(body, 16, 0x8005)


def constant(value):
    return b"\x00" + pack(">h", value)


def verbatim(values):
    return b"\x02" + pack(f">{len(values)}h", *values)


def vectors():
    # Frame sequence passes the one-byte number boundary. Last frame has one sample.
    chunks = [frame(16, constant(i - 64), i) for i in range(128)]
    chunks.append(frame(1, constant(32767), 128))
    samples = b"".join(pack("<h", i - 64) * 16 for i in range(128)) + pack("<h", 32767)
    yield "number", stream(2049) + b"".join(chunks), 48000, 1, samples

    values = [-32768, 32767, -1, 0, 1, 124, -200, 255] * 2
    first = frame(16, constant(-31) + verbatim(values), fmt=24)
    tail = frame(3, verbatim(values[:3]) + constant(32767), number=1, fmt=16)
    meta = stream(19, 2, sizes=(len(tail), len(first)), extra=b"\x81\x00\x00\x03\x00\x00\x00")
    samples = (b"".join(pack("<hh", -31, v) for v in values)
               + b"".join(pack("<hh", v, 32767) for v in values[:3]))
    yield "mixed", meta + first + tail, 48000, 2, samples

    for code, rate, field in [(12, 44000, b"\x2c"), (13, 44101, pack(">H", 44101)),
                              (14, 96000, pack(">H", 9600))]:
        data = frame(257, constant(-32768), rate_code=code, rate_bytes=field)
        yield f"rate-{code}", stream(257, rate=rate, block=257) + data, rate, 1, b"\x00\x80" * 257


def rejected():
    mono = stream(16)
    payload = constant(-1)
    valid = frame(16, payload)
    # Truncate at every byte, then truncate late after a complete frame.
    for i in range(len(mono + valid)):
        yield f"prefix-{i}", (mono + valid)[:i], None
    yield "late", stream(32) + valid + frame(16, payload, 1)[:-1], "Truncated"
    for i in [6, 8, len(valid) - 1]:
        damaged = bytearray(valid)
        damaged[i] ^= 1
        yield f"checksum-{i}", mono + damaged, "Checksum"
    for name, header in [
        ("unknown-total", stream(0)), ("depth", stream(16, depth=24)),
        ("surround", stream(16, channels=3)),
    ]:
        yield name, header + valid, "Unsupported"
    yield "limit", stream(16777217) + valid, "Limit"
    for name, header in [
        ("zero-rate", stream(16, rate=0)), ("small-block", stream(16, block=15)),
        ("short-count", stream(15)), ("bounds", stream(16, sizes=(90, 50))),
        ("min-size", stream(16, sizes=(len(valid) + 1, 0))),
        ("max-size", stream(16, sizes=(0, len(valid) - 1))),
        ("repeated-info", stream(16, extra=b"\x80\x00\x00\x22" + mono[8:])),
    ]:
        yield name, header + valid, "Malformed"
    yield "missing-frame", stream(32) + valid, None
    yield "unexpected-frame", mono + valid + frame(16, payload, 1), "Malformed"
    yield "early-short", stream(20) + frame(4, payload) + frame(16, payload, 1), "Malformed"
    yield "variable", mono + b"\xff\xf9" + valid[2:], "Unsupported"
    yield "truncated-metadata", stream(16, extra=b"\x81\xff\xff\xff"), "Truncated"
    for fmt in (0x88, 0x98, 0xa8, 0x0c):
        yield f"format-{fmt}", mono + frame(16, payload, fmt=fmt), "Unsupported"
    for tag in (1, 16, 24, 64, 126):
        yield f"subframe-{tag}", mono + frame(16, bytes([tag]) + bytes(16)), "Unsupported"
    for name, options in [
        ("rate", dict(rate_code=9)), ("reserved-rate", dict(rate_code=15)),
        ("reserved-block", dict(block_code=0)), ("depth-bit", dict(fmt=9)),
        ("wrong-channels", dict(fmt=24)), ("sequence", dict(number=1)),
        ("overlong", dict(number=b"\xc0\x80")), ("bad-continuation", dict(number=b"\xc2\x7f")),
    ]:
        yield name, mono + frame(16, payload, **options), "Malformed"
