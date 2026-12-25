"""Repeatable 128 × 128 planar 4:2:0 images for codec tests and measurements."""


def corpus():
    side = 128
    n = side * side
    neutral = bytes([128]) * (n // 2)
    yield "neutral", side, side, bytes([128]) * n + neutral

    # Mild diagonal gradient. Steps cross the DC coefficient decision thresholds.
    ramp = bytes(88 + (x + y) // 3 for y in range(side) for x in range(side))
    yield "ramp", side, side, ramp + neutral

    # Four colored quadrants with texture on a subset of the luma blocks.
    y = bytes(72 + (x // 64) * 64 + (j // 64) * 36
              + ((x ^ j) % 40 if (x // 16 + j // 16) % 4 == 1 else (x + 3 * j) % 5)
              for j in range(side) for x in range(side))
    cb = bytes(84 + (x // 32) * 80 for j in range(64) for x in range(64))
    cr = bytes(104 + (j // 32) * 40 for j in range(64) for x in range(64))
    yield "mixed", side, side, y + cb + cr

    state = 31
    noise = bytearray()
    for _ in range(n + n // 2):
        state = (1664525 * state + 1013904223) & 0xffffffff
        noise.append(state >> 24)
    yield "noise", side, side, bytes(noise)
