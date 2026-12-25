# Decode one H.264 intra picture

[`intra::decode`](../src/intra.rt) accepts one complete Annex B access unit
as a byte slice. It returns three owned, tightly packed 8-bit planes in
Y, Cb, Cr order and a [4:2:0 layout](layout.md). This is a library
experiment. The [test adapter](../tests/intra/main.rt) writes raw YUV to
stdout only on success. There is no MP4 extraction, color conversion or
display step.

## Accepted syntax

The decoder reads the following subset of H.264 in raster order. It uses
the [AVC bit reader](../src/avc.rt) for emulation prevention, bit fields,
Exp-Golomb codes and trailing bits.

- At most 65,536 input bytes. Exactly three NAL units, each prefixed by
  `00 00 00 01`. The headers must be `67` (SPS), `68` (PPS) and `65` (IDR).
  No other units or extra bytes are allowed.
- The SPS starts with `42 c0 0a` for Constrained Baseline level 1, 8-bit
  4:2:0. Require ID 0, four frame-number bits, picture order count type 2,
  one reference frame and no frame-number gaps. Each axis spans 1–8
  macroblocks, or 16–128 pixels. Require progressive frames and direct
  8×8 inference. No cropping or VUI.
- PPS 0 references SPS 0. Require CAVLC, no bottom-field picture order
  counts, one slice group, one default reference per list, no weighting,
  initial QP 48, initial QS 26 and zero chroma offset. Require deblocking
  control, no constrained-intra flag, no redundant pictures or extensions.
- One I slice (type 2 or 7) starts at macroblock zero. PPS, frame number,
  IDR picture ID, both reference marking flags and QP delta are zero.
  Deblocking is disabled. Every block must parse before plane allocation.
- `I_PCM` carries zero alignment bits and 256 Y, 64 Cb and 64 Cr bytes.
  The other supported types are Intra16×16 vertical, horizontal and DC
  with no luma AC or chroma residual. Chroma prediction may independently
  use DC, horizontal or vertical. Missing references for a directional mode
  are errors. The macroblock QP delta must be zero.
- The only luma DC choices are no coefficients or a single trailing one
  (either sign) at scan position zero. For this subset the neighboring
  4×4 blocks contribute either 16 (PCM) or 0 (no AC) to the context.
  This selects the CAVLC coefficient token table for `nC = 0` or
  `nC ≥ 8`. After a nonzero token, require zero preceding zeros.

## Reconstruction and bounds

Vertical prediction copies the top edge, horizontal copies the left edge.
DC prediction rounds the mean of available edge samples to nearest with
ties up. With no neighbors the prediction is 128. Luma uses one mean of
0, 16 or 32 available samples. Chroma uses separate 4×4 quadrants. When
both edges exist the upper-right quadrant uses only the top and the
lower-left only the left. The other two use both edges. With one edge
available all four use that edge. A sum fits in 16 bits because the maximum
is 32 × 255 = 8,160.

Only the DC term of the inverse luma Hadamard transform can contribute.
A coefficient of +1 or −1 therefore gives the same signed value in all 16
blocks. At QP 48, inverse scaling gives ±640 per block. The inverse 4×4
transform with only this DC term gives a spatial correction of ±10 after
rounding by 64. The decoder specializes that calculation to three cases.
It clips prediction plus correction to 0–255. For example, prediction
250 with +1 yields 255, while prediction 6 with −1 yields 0.

A macroblock at column `c` and row `r` starts at (16c, 16r) in Y and
(8c, 8r) in Cb and Cr. Every write checks the column and the byte address
`y × stride + x`. Maximum plane lengths are 16,384, 4,096 and 4,096 bytes.

The verifier checks NAL cursor progress, dimension bounds, rounded means
on success, exact saturated correction and the offset and contents of a
single plane update. A successful decode returns the declared plane lengths.
The [shared edge proof](encoder.md#verification) covers neighbor reads
given agreement on the previously reconstructed region. Proving that
traversal writes every coordinate exactly once remains open. Bitstream interpretation, CAVLC table
selection and equivalence to a full decoder remain test claims.

## Independent checks

[Generated inputs](../tests/intra/inputs.py) cover all supported prediction
modes, mixed PCM and predicted neighbors, signed corrections, clipping at
both ends, emulation prevention and the maximum dimensions. The first
unsupported prediction mode tested is Intra16×16 plane (macroblock type 4).
A complete 32×32 example supplies three PCM neighbors. FFmpeg decodes
it, while RattleAV rejects the last block without emitting pixels.

The [comparison](../tests/intra/check.py) checks each plane against
[SHA-256 snapshots](../tests/intra/planes.json) from the single-threaded
native H.264 decoder in [FFmpeg 7.1.6-0+deb13u1](../fixtures/README.md#reference-build).
With fixtures enabled, it also compares every byte of each plane with a
fresh local decode. Run from the repository root with the
[toolchain prerequisites](toolchain.md).

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

To refresh the hashes with a separately built test adapter, run
`python3 -B tests/intra/check.py PATH_TO_ADAPTER --refresh`. Refresh
requires the exact pinned decoder version and byte equality.
