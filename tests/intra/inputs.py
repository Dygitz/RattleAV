"""Generate tiny Baseline IDRs from syntax elements, without an encoder."""
START = b"\x00\x00\x00\x01"


def ue(n):
    code = f"{n + 1:b}"
    return "0" * (len(code) - 1) + code


def se(n):
    return ue(2 * abs(n) - (n > 0))


def nal(kind, bits):
    bits += "1"
    bits += "0" * (-len(bits) % 8)
    data = bytearray()
    for i in range(0, len(bits), 8):
        b = int(bits[i:i + 8], 2)
        if b <= 3 and data.endswith(bytes(2)):
            data.append(3)
        data.append(b)
    return START + bytes([0x60 | kind]) + data


def frame(cols, rows, blocks, *, profile=66, entropy=0, deblock=1, slice_type=7,
          qp=48, first=0, width=None, extra=""):
    sps = (f"{profile:08b}" + "11000000" + "00001010" + ue(0) + ue(0) + ue(2) + ue(1)
           + "0" + ue((width or cols) - 1) + ue(rows - 1) + "1100")
    pps = (ue(0) + ue(0) + str(entropy) + "0" + ue(0) * 3 + "000" + se(qp - 26)
           + se(0) + se(0) + "100")
    bits = ue(first) + ue(slice_type) + ue(0) + "0000" + ue(0) + "00" + se(0) + ue(deblock)
    for n, block in enumerate(blocks):
        if isinstance(block, bytes):
            bits += ue(25)
            bits += "0" * (-len(bits) % 8)
            bits += "".join(f"{v:08b}" for v in block)
        elif isinstance(block, str):
            bits += block
        else:
            mode, chroma, dc = block
            bits += ue(mode + 1) + ue(chroma) + se(0)
            wide = ((n % cols and isinstance(blocks[n - 1], bytes)) or
                    (n >= cols and isinstance(blocks[n - cols], bytes)))
            if dc == 0:
                bits += "000011" if wide else "1"
            else:
                bits += ("000001" if wide else "01") + str(int(dc < 0)) + "1"
    return nal(7, sps) + nal(8, pps) + nal(5, bits + extra)


def pattern(seed=1):
    return bytes((i * seed * 5 + i * i + (i >> 2) + seed * 73) % 256 for i in range(384))


def samples():
    dc = (2, 0, 0)
    plus, minus = (2, 0, 1), (2, 0, -1)
    h, v = (1, 1, 1), (0, 2, -1)
    a, b = pattern(), pattern(3)
    yield "neutral", 1, 1, [dc]
    yield "positive", 1, 1, [plus]
    yield "negative", 1, 1, [minus]
    yield "pcm", 1, 1, [a]
    yield "clip-high", 2, 1, [bytes([255]) * 384, h]
    yield "clip-low", 1, 2, [bytes(384), v]
    yield "horizontal", 2, 1, [a, h]
    yield "vertical", 1, 2, [b, v]
    yield "both", 2, 2, [a, b, pattern(5), plus]
    yield "mixed", 3, 2, [dc, a, h, b, minus, v]
    yield "wide", 8, 8, [pattern(i + 1) if i % 7 == 0 else (2, 0, i % 3 - 1)
                         for i in range(64)]


def unsupported_plane():
    # Top, left and top-left are all available for the fourth block.
    return frame(2, 2, [pattern(), pattern(3), pattern(5), (3, 0, 0)])


def failures():
    dc = [(2, 0, 0)]
    base = frame(1, 1, dc)
    for name, changes in [
        ("profile", dict(profile=100)), ("CABAC", dict(entropy=1)),
        ("deblocking", dict(deblock=0)), ("slice type", dict(slice_type=0)),
        ("changed QP", dict(qp=47)), ("start address", dict(first=1)),
        ("too wide", dict(width=9)),
    ]:
        yield name, frame(1, 1, dc, **changes), 5
    yield "plane mode", unsupported_plane(), 5
    yield "Intra4x4", frame(1, 1, [ue(0)]), 5
    yield "AC", frame(1, 1, [ue(15)]), 5
    yield "chroma plane", frame(1, 1, [(2, 3, 0)]), 5
    yield "extra frame", base + base, 5
    yield "non-IDR", base.replace(START + b"\x65", START + b"\x61"), 5
    yield "nonzero QP delta", frame(1, 1, [ue(3) + ue(0) + se(1)]), 5
    yield "coeff token", frame(1, 1, [ue(3) + ue(0) + se(0) + "001"]), 5
    yield "missing left", frame(1, 1, [(1, 0, 0)]), 4
    yield "missing top", frame(1, 1, [(2, 2, 0)]), 4
    yield "bad stop bit", frame(1, 1, dc, extra="0"), 4
    yield "dangling escape", base + b"\x00\x00\x03", 4
    yield "oversize", bytes(65537), 5
    late = frame(2, 1, [pattern(), ue(0)])
    yield "unsupported second block", late, 5
    escaped = frame(1, 1, [bytes(384)])
    for i in range(len(escaped)):
        yield f"prefix {i}", escaped[:i], None
