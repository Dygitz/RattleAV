# Write one H.264 CAVLC residual

[`putvlc::write`](../src/putvlc.rt) appends one residual block to the slice
bit writer. It accepts the same scan order and context as
[`cavlc::read`](../src/cavlc.rt). It returns the number of nonzero
coefficients for following blocks. The caller computes the neighbor
context and handles coded block flags. On failure discard the enclosing
slice, since earlier bits may already have been appended.

| Maximum coefficients | Occupied slots in the 16-entry input | Context |
| ---: | --- | --- |
| 4 | Chroma DC in 0–3 | 0 |
| 15 | AC in 1–15, with DC reserved | 0–16 |
| 16 | Full block or Intra16 luma DC in 0–15 | 0–16 |

Unused slots must be zero. For example, with 16 positions and context 0,
a single +1 at position zero gives `01` for the token, `0` for the sign
and `1` for zero skipped coefficients. The bit writer emits `0101`
without aligning. The enclosing NAL writer handles trailing bits and
emulation prevention.

## Representation and limits

The symbol tables use the H.264 VLC assignments already present in the
decoder, indexed in the opposite direction. Each entry packs the code
length above the four low bits of the code. Length zero is invalid.
Contexts 8–16 use the fixed six-bit token. Only the last three consecutive
unit magnitudes can use the trailing sign syntax. Other levels use a unary
prefix up to 15, the adaptive suffix length from 0 through 6 and a 12-bit
tail on escape. The first level after fewer than three trailing ones omits
the two codes for ±1.

Magnitudes through 2,048 fit for every suffix state. Higher values through
2,528 are accepted only when representable in the current state. For
example, a lone 2,064 fits and 2,065 fails. This range describes the
entropy syntax. The inverse transform imposes its own limits.

## Checks

The writer checks input shape, token and table indices, level range,
escape width and zero counts. The gap contract proves that removing the
run and one nonzero reaches the next earlier position without exhausting
more zeros than remain. On success the write contract proves a count
within the block capacity, a final partial-byte length below eight and
an increase of 1–638 bits, matching the decoder's bound.

Run `bash scripts/verify-smoke.sh` with the [pinned tools](toolchain.md).
The [Rattle driver](../tests/putvlc/main.rt) writes at several bit
alignments and reads each block back with the production decoder.
The [independent Python reader](../tests/putvlc/check.py) uses the
[reference codewords](../tests/cavlc/check.py), expands runs in increasing
scan order and checks the exact stopping bit. The suite also compares
the emitted bits with the Python encoder. All 1,093 vectors agreed,
including trailing signs, escapes, sparse and full blocks, each token
class and the reserved AC slot. Eleven out-of-range or malformed cases
failed as expected. These tests check serialization and ordering beyond
the arithmetic contracts.
