"""Independent search using a separate, initially blank decoder surface."""
from syntax import frame


def stripes():
    for vertical in (False, True):
        pixels = bytearray()
        for n in (128, 64, 64):
            for j in range(n):
                for i in range(n):
                    pixels.append((19 * (i if vertical else j) + 37) % 256)
        yield "vertical" if vertical else "horizontal", 128, 128, bytes(pixels)


def predictions(out, offset, stride, x, y, side):
    def avg(values):
        return (sum(values) + len(values)//2)//len(values) if values else 128
    k = offset + y*stride+x
    top = list(out[k-stride:k-stride+side]) if y else []
    left = [out[k-1+i*stride] for i in range(side)] if x else []
    if side == 16:
        yield 2, [avg(top + left)]*256
    else:
        a, b = avg(top[:4] + left[:4]), avg(top[4:] or left[:4])
        c, d = avg(left[4:] or top[:4]), avg(top[4:] + left[4:])
        yield 0, ([a]*4 + [b]*4)*4 + ([c]*4 + [d]*4)*4
    if left:
        yield 1, [v for v in left for _ in range(side)]
    if top:
        yield 0 if side == 16 else 2, top*side


def reference(data, w, h, cap):
    out = bytearray(len(data))
    stats = [[0]*4 for _ in range(7)]
    blocks = []
    for y in range(0, h, 16):
        for x in range(0, w, 16):
            indices = []
            planes = []
            for start, sub in [(0, 1), (w*h, 2), (5*w*h//4, 2)]:
                side = 16//sub
                stride = w//sub
                planes.append(dict(predictions(out, start, stride, x//sub, y//sub, side)))
                indices += [start + (y//sub+j)*stride + x//sub+i
                            for j in range(side) for i in range(side)]
            raw = bytes(data[k] for k in indices)

            def candidate(slot, orig, proposed):
                errors = [abs(a-b) for a, b in zip(orig, proposed)]
                total = sum(d*d for d in errors)
                allowed = max(errors) <= cap
                stats[slot][0] += 1
                stats[slot][1] += allowed
                stats[slot][2] += total
                return total if allowed else None

            luma, chroma = [], []
            for mode, plane in planes[0].items():
                for coeff in (0, 1, -1):
                    values = [max(0, min(255, p + coeff*10)) for p in plane]
                    score = candidate(mode, raw[:256], values)
                    if score is not None:
                        luma.append((score, mode, coeff, values))
            for mode, plane in planes[1].items():
                values = plane + planes[2][mode]
                score = candidate(3+mode, raw[256:], values)
                if score is not None:
                    chroma.append((score, mode, values))
            candidate(6, raw, raw)
            if luma and chroma:
                _, ym, coeff, a = min(luma, key=lambda v: v[0])
                _, cm, b = min(chroma, key=lambda v: v[0])
                stats[ym][3] += 1
                stats[cm+3][3] += 1
                blocks.append((ym, cm, coeff))
                pixels = a+b
            else:
                stats[6][3] += 1
                blocks.append(raw)
                pixels = raw
            for k, v in zip(indices, pixels):
                out[k] = v
    return frame(w//16, h//16, blocks), bytes(out), stats
