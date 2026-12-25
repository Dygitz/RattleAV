# Reconstruct progressive AVC intra pictures

Pass one validated IDR unit from the [MP4 access reader](access.md) to
[`picture::decode`](../src/picture.rt). The result owns three packed,
filtered planes at coded size. Call `picture::visible(&frame, unit.config)`
to obtain a contiguous 8-bit planar Y, Cb, Cr buffer at display size. An
invalid picture returns an error before exposing any part of that picture.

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

The [access limits](access.md) cap the picture at 120 × 68 macroblocks.
The coded planes occupy at most 3,133,440 bytes, plus a fixed-size record
per macroblock and the compressed access unit. A visible copy can occupy
another 3,133,440 bytes. This path supports progressive 8-bit 4:2:0 with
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
