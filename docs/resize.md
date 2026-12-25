# Resize a planar YUV420 view

The [scalar resizer](../src/resize.rt) reads a [crop view](crop.md) and
its three original byte slices. It checks the view against their lengths,
including the independent strides. Use a full-frame view to skip cropping.
The caller owns the input and output. No intermediate image is allocated.

```rust
let n = resize::size(width, height)?;
let mut out = vec![0u8; n];
resize::scale(view, y, cb, cr, width, height, &mut out)?;
```

Both axes of the visible crop and destination must be in 1–32,768.
Use exactly `n` output bytes. The result contains consecutive Y, Cb and
Cr planes, with no padding. For a 5 × 3 output the planes take 15, 6 and
6 bytes. Invalid views, unsupported dimensions and wrong output lengths
are rejected before writing.

## Pixel centers and rounding

Each plane uses its own width and height. The chroma dimensions round up
on both axes, even for a partial last cell. The transform uses the original
code range and works on each plane's grid without color conversion or chroma
resiting. Carry the matrix and range through unchanged. For even input
and output sizes, this transform preserves centered chroma. A left-sited
input can require a phase correction. For odd luma sizes the ratio of the
chroma dimensions can differ from the luma ratio. Callers needing exact
siting must account for these cases separately.

On one axis of source size `S` and destination size `D`, output index
`i` samples the source at `(i + 1/2) × S / D − 1/2`. Clamp this position
to `[0, S − 1]` within the view. A one-pixel axis always uses that pixel.
For fractional part `f`, assign the right neighbor weight
`floor(4096 × f + 1/2)` and the left neighbor the remainder of 4096.
Use the same rule for the vertical neighbors. Keep the horizontal sums
unrounded. Add 2²³ to the combined sum and divide by 2²⁴, rounding ties up.

Reduction uses this same four-sample kernel. Strong reductions can alias.
The existing [2× Gray8 box filter](scale.md) has different edge rules
for odd sizes.

## Verification and measurements

The contracts bound the tap indices and prove that each pair of weights
sums to 4096. Horizontal sums are at most 1,044,480. Even after adding
the rounding bias the vertical sum is at most 4,286,578,688, within
`u32`. The size contract establishes the output length. Rattle checks
the destination splits, row slices and individual writes for bounds.
Center placement and whole-image equivalence are checked by tests.

The [test harness](../tests/resize/check.py) quantizes rational coordinates
and computes one four-term dot product per output pixel. All 669 planes
matched byte for byte. Cases include odd dimensions, extreme aspect
ratios, ties, constant fields, offset crops and distinct padding per plane.

The external checks resize each plane separately as full-range grayscale,
using a seeded random crop. Each entry is the maximum absolute difference
in 8-bit code values across the listed cases.

| Scaler | Luma dimensions, input → output | Y | Cb | Cr |
| --- | --- | ---: | ---: | ---: |
| FFmpeg 7.1.6, bilinear + accurate_rnd + bitexact | 32×18 → 48×36, 35×21 → 63×37 | 1 | 1 | 1 |
| Pillow 13.0.0, affine bilinear | Both enlargements above, 59×39 → 20×13, 32×18 → 13×27 | 1 | 1 | 1 |

FFmpeg's bilinear reduction can widen the filter. Compare reductions
with Pillow's affine transform, which uses two neighbors per axis.
Both comparisons fail above a one-code difference on these fixtures.
These measurements give no worst-case guarantee for other inputs.

Run the [fixture suite](toolchain.md#what-passes) for the rational
reference and FFmpeg checks. For the optional affine comparison install
Pillow and run the same suite with the extra environment variable below.

```sh
RATTLE_RESIZE_PILLOW=1 RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```
