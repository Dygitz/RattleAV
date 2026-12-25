# RGB24 and YUV420 conversion

The [color module](../src/color.rt) converts one progressive 8-bit frame in
either direction. RGB is packed R′, G′, B′ in full range. YUV here means
three separate Y′, Cb, Cr planes. The matrix acts on nonlinear signals.
Primaries and transfer characteristics stay the caller's responsibility.
There is no gamma, gamut, HDR or alpha processing.

## Supply a color tag

```rust
let frame = Frame::new(w, h, Some(Matrix::Bt709), Some(Range::Limited),
                       Some(Siting::Center))?;
let tag = to_rgb(frame, y, cb, cr, strides, rgb, rgb_stride)?;
from_rgb(tag, rgb, rgb_stride, y_out, cb_out, cr_out, out_strides)?;
```

Choose the tags from known metadata or an explicit caller override. Pass
`None` for an unknown or unsupported field to get `Error::Unspecified`.
The converter never infers a matrix from resolution. The current AVC reader
skips the color description, so decoding alone does not supply these tags.

Both functions validate every [layout](layout.md) before writing. Use byte
strides in Y′, Cb, Cr order and a separate RGB byte stride. Supply disjoint
output buffers with space for all rows, including final-row padding.
Widths and heights must be positive. Chroma dimensions round up independently.
Invalid lengths, strides or dimensions yield `Error::Layout`. Padding stays
untouched. The module allocates no frame buffers.

Both functions return the input descriptor on success. Its tag describes
the YUV side of the conversion, including when retained alongside RGB as the
recipe for conversion back. Clipping, quantization and subsampling can lose
information. For example, a centered red and blue pair shares one chroma
sample even if their input colors differ.

After a geometry operation that preserves the sampling phase, use
`tag.with_size(new_w, new_h)?` to carry the three fields unchanged. An
even-origin crop preserves both supported sitings. Independent plane-center
scaling preserves centered siting for even input and output dimensions.
It does not generally preserve left siting or the phase at odd edges.
Reject incompatible combinations or explicitly resample the chroma before
reusing a tag. Changing the descriptor alone never moves samples.

## Numerical conventions

| Matrix | Kr | Kg | Kb |
| --- | ---: | ---: | ---: |
| `Bt601` | 0.2990 | 0.5870 | 0.1140 |
| `Bt709` | 0.2126 | 0.7152 | 0.0722 |

| Range | Y′ black | Y′ span | Cb and Cr center | Chroma span |
| --- | ---: | ---: | ---: | ---: |
| `Limited` | 16 | 219 | 128 | 224 |
| `Full` | 0 | 255 | 128 | 255 |

Normalize each RGB byte by 255. Compute `L = Kr·R′ + Kg·G′ + Kb·B′`,
`U = (B′ − L) / (2·(1 − Kb))` and `V = (R′ − L) / (2·(1 − Kr))`.
Store `black + spanY·L`, `128 + spanC·mean(U)` and `128 + spanC·mean(V)`.
For the inverse, remove the offsets and divide by the spans, solve for R′
and B′, then recover G′ from the luma equation before rounding any channel.
Accept all byte codes, including excursions beyond nominal limited range.
Round each final code once to nearest with ties toward positive infinity,
then saturate to 0–255. For example, full-range pure blue gives Cb 255.5,
which saturates to 255.

- `Center` places chroma halfway between the two rows and columns of each
  2×2 tile. Average the four unrounded chroma values.
- `Left` places chroma on the left column halfway between rows. Average
  the two unrounded chroma values in that column.

Replicate a missing last column or row. Decode both sitings by nearest
neighbor expansion onto the same tile, resolving horizontal ties to the left.

## Verification

The total arithmetic helpers bound the signed matrix products, require
positive divisors, and prove all three branches of byte saturation. The
inverse bounds luma and both chroma contributions by 700,000,000 each
before weighting. Products and sums fit signed 64 bits. The final rounding
bias and division use signed 128 bits. Contracts also check byte bounds,
panic freedom of both conversion loops and preservation of the color tag.

Matrix accuracy, sampling phase and row contents are differential tests.
Run `bash scripts/verify-smoke.sh` with the [pinned toolchain](toolchain.md).
The [reference](../tests/color/check.py) uses Python fractions, applies
the normalized equations at full resolution and averages only in-bounds
pixels. The tolerance is zero bytes per channel. All 368 frame cases
matched exactly across both directions and all eight tag combinations.
They include color bars, primaries, all 256 gray levels, range endpoints,
odd dimensions, randomized pixels and sentinel padding. The [driver](../tests/color/main.rt)
also checks missing metadata, short buffers and invalid strides. Its
`geometry` test carries the tag from a padded BT.709 frame through an
[aligned crop](crop.md) and a [2× reduction](resize.md), then checks
the tag and all 12 output RGB bytes.
