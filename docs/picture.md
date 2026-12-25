# Reconstruct progressive AVC pictures

Create one [`picture::Decoder`](../src/picture.rt) per [access stream](access.md).
Call `decoder.next(&unit)` once for each unit in decode order. The first
unit must be an IDR. The result is a contiguous buffer at display size,
in Y, Cb, Cr order with tightly packed 8-bit samples. An invalid picture
returns an error before exposing any part of that picture.

The decoder retains one filtered picture at coded size. An IDR drops that
reference and restarts the frame number. A P picture requires a reference
on the same track, matching dimensions and the next frame number, including
wraparound. Failure clears the reference. Never mix units from different
streams. After seeking, initialize a new decoder at a sync IDR.

## Decoding order

Each slice starts exactly at the next macroblock in raster order. Its limit
is the following slice's first address or the end of the coded picture.
Decoding must reach that address and exhaust the slice data at the same
time. Missing blocks, overlapping slices, extra data and out-of-range QP
changes fail the picture. The reader accepts zero reference pictures in
an all-IDR stream and at most one otherwise.

- The [predictor](../src/predict.rt) supports all nine Intra4×4 modes, all
  four Intra16×16 modes and all four 8×8 chroma modes. A required missing
  neighbor is an error. DC uses available edges or 128. An unavailable
  top-right extension replicates the last available top sample.
- Only reconstructed, unfiltered samples from the same slice may predict
  a block. A 4×4 predictor can see an earlier block in this macroblock
  but cannot see a later block, even when it is on the previous pixel row.
- The [coefficient decoder](cavlc.md) uses the neighboring 4×4 nonzero
  counts. The [inverse transforms](transform.md) apply each residual before
  the next prediction. I_PCM reads aligned raw samples and supplies a
  count of 16 to adjacent blocks.
- After all slices succeed the [in-loop filter](../src/deblock.rt) visits
  vertical then horizontal edges in each macroblock. Intra edges use
  strength 4 at macroblock boundaries and 3 within the block. Filter mode
  1 disables filtering. Mode 2 excludes edges shared with another slice.
  The decoder crops only after filtering.

## Predictive pictures

P slices can contain intra blocks, P_Skip and every single-reference L0
partition shape from 16×16 down to 4×4. The skip count must fit the rest
of the slice. A skipped block has no residual. Coded blocks accept luma
and chroma residuals with the inter coded-block-pattern mapping.

The [motion predictor](../src/motion.rt) derives neighboring candidates
from earlier partitions in the same slice. It selects directional or
median prediction, handles the zero-vector skip rule and adds signed motion
differences. Vectors use quarter-luma-pixel units, limited to −8192 through
8191 horizontally and −2048 through 2047 vertically.

Motion compensation uses the uncropped reference. Each tap extends the
nearest coded edge. Luma half-pixel values use six taps, retaining full
intermediate precision on diagonals. Quarter positions average adjacent
predictions. Chroma uses bilinear interpolation at eighth-pixel resolution.
Deblocking between inter blocks uses strength 2 for nonzero luma
coefficients, 1 for a motion difference of at least four quarter units
on either axis and 0 otherwise. Intra boundaries retain the intra rules.

## Memory and limits

The [access limits](access.md) cap the picture at 120 × 68 macroblocks.
The reference and current picture each use at most 3,133,440 bytes of
coded planes. The old reference is released before allocating the visible
copy. One fixed-size record per macroblock, input metadata and compressed
access units add to these costs. This path supports progressive 8-bit 4:2:0 with
CAVLC. It does not handle CABAC, interlacing or 8×8 luma transforms.

## Verification

Rattle checks raster bounds at slice entry, neighbor availability bounds,
row addresses, signed clipping, QP range and predictor rounding. Exact
slice consumption and coverage are runtime checks. These checks do not
prove the entire decoding algorithm equivalent to the standard.

The [picture tests](../tests/picture/check.py) compare all visible planes
of 59 synthetic IDRs with a digest generated using FFmpeg 7.1.6-0+deb13u1.
They cover every prediction mode, PCM neighbors, independent slices, crops,
and nonzero filter offsets. Eleven invalid inputs cover missing references,
invalid syntax and mismatched coverage. With fixtures enabled the suite
also compares every byte with the local FFmpeg decoder and generates
additional libx264 files up to 1920 × 1080.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```


The [predictive comparisons](../tests/picture/inter.py) cover every
fractional phase, clipped edges, partition shapes, mixed subpartitions,
skip runs and reference restarts. The 222 pictures have pinned FFmpeg
digests. A missing reference, bad runs, malformed partitions and oversized
vectors must fail. Live tests add moving and cropped content, multiple
slices, frame number wraparound and IDR resets. Rattle checks skip
containment, neighbor and tap address bounds, edge extension and rounded
averages. Vector selection and exact filter behavior are tested separately.
