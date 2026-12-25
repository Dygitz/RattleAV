# CAVLC residual blocks

[`cavlc::read`](../src/cavlc.rt) consumes one coded residual block at
the current bit position in an unescaped H.264 slice. It returns a count
of nonzero levels and 16 signed values in scan order. The caller supplies
a [bit cursor](../src/avc.rt), the exclusive slice end and the neighboring
context. For an [MP4 slice](access.md), call
`cavlc::read(&mut bits, slice.end_bit, max_coeff, nc)` with the cursor
positioned at the coefficient token in `slice.rbsp`. A failed call leaves
the position unchanged. Only a complete block within the bit interval
advances the cursor. Pass the result to the [inverse transforms](transform.md).

| Block | `max_coeff` | `nc` argument | Positions used |
| --- | --- | --- | --- |
| Luma 4×4 or Intra16×16 luma DC | 16 | 0–16 | 0–15 |
| Intra16×16 luma AC or chroma AC | 15 | 0–16 | 1–15, leaving DC zero |
| Cb or Cr DC in 4:2:0 | 4 | 0, selecting the special chroma table | 0–3 |

For the first two rows, derive `nc` from neighboring nonzero counts under
the slice's availability rules. When both neighbors are available use
their average rounded up. Use the available count for a single neighbor
and zero for neither. The [picture decoder](picture.md) handles coded block patterns,
implicit zero blocks, scan conversion, inverse scaling and prediction.

## Limits and syntax

The implementation follows [ITU-T H.264](https://www.itu.int/rec/T-REC-H.264)
sections 7.3.5.3.1 and 9.2, Tables 9-5 through 9-10 and the Baseline
restriction on `level_prefix` in Annex A. It handles 8-bit 4:2:0 with
CAVLC. CABAC, other chroma formats and 8×8 transforms are outside this API.

- The token selects up to 16 coefficients and up to three trailing signs.
  For `nc` at least eight the token occupies six bits. Other contexts use
  a prefix search bounded by 16 bits. A token with too many coefficients
  or signs is malformed.
- The decoder reads levels from the last nonzero position backwards.
  The adaptive suffix length starts at zero or one and reaches at most
  six. A prefix of 14 with zero suffix length uses four extra bits.
  Prefix 15 uses a 12-bit escape. A six-bit suffix length and the largest
  escape give code `15 × 64 + 4095 = 5055`, hence magnitude 2528.
  A longer prefix is unsupported in Baseline.
- The total zero count must fit the remaining positions. Each explicit
  run must fit the remaining zeros. The final run is implicit. For
  example, three nonzero levels and two zeros put the last nonzero
  level at index four in a full block. If its run is one, the preceding
  nonzero level goes at index two. AC-only indices are one higher.
- Truncated codes, invalid VLCs, impossible runs and invalid positions
  fail without returning a block. The decoder uses fixed local arrays.
  A successful block consumes at most 638 bits by the conservative sum
  of 16 token bits, 16 levels of 28 bits, nine zero-count bits and
  15 runs of 11 bits.

## Evidence

The verifier checks cursor progress of 1–638 bits on success, containment
within the supplied end and an unchanged cursor on failure. It also checks
the token count and sign bounds, the signed range and
nonzero result of `level`, its suffix update range and the division used to
recover magnitude. The `place` contract proves the output index, the
reserved AC slot, and conservation of the zero count across each run.
The mapping from VLC bits to symbols and the caller's context selection
remain separate from those arithmetic proofs.

The [reference encoder and tests](../tests/cavlc/check.py) exercise every
supported token, zero count and run code, positive and negative escapes,
suffix transitions and seeded sparse and dense inputs. They check the next
bit position as well as the decoded count and every level. Truncation
cases end exactly at the final available bit. The [transform
tests](../tests/transform/check.py) also compare reconstructed pixels
with FFmpeg when fixtures are enabled. Follow the [toolchain
instructions](toolchain.md) to run the suite.
