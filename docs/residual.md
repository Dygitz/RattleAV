# Quantized Intra16×16 pictures

[`residual::idr(input, width, height, qp, idr_id)`](../src/residual.rt)
returns Annex B bytes (SPS, PPS and a reference IDR) and the reconstructed
picture. Supply tightly packed 8-bit Y, Cb, Cr planes in 4:2:0 order.
Both dimensions must be multiples of 16 from 16 through 128. The IDR
identifier fits in one byte. Choose a fixed luma QP from 12 through 48.
Chroma uses the [decoder's mapping](transform.md) with zero offset.
The function rejects other dimensions, a mismatched input length, unsupported
levels or inverse transform ranges, and output larger than 65,536 bytes.

The picture has one progressive slice with deblocking disabled. The
[encoder's headers](encoder.md) signal Constrained Baseline level 1.
There is no rate controller, bitrate guarantee or level buffer check.
Quantization can introduce visible distortion, especially near QP 48.

## Prediction and residuals

Luma uses the smallest sum of absolute differences over available DC,
vertical and horizontal predictions, breaking ties in that order. Chroma
uses DC. The encoder keeps the current source samples intact until it has
formed all predictions for a plane of the macroblock. It then applies
the decoder's inverse scaling, transform, addition and clipping. The
reconstructed top and left edges feed later predictions. A caller encoding
a following P picture can use the returned planes directly as its reference.

Each 4 × 4 block of signed differences goes through the integer transform
by rows and columns. Its DC coefficient is the sum of the 16 inputs.
Let `D(i,j)` be the decoder's inverse scaling factor at the plane QP and
`N = [4, 5, 4, 5]` the normalization factors for the paired forward and
inverse transforms. Round the following quantities to the nearest integer,
with ties away from zero.

| Component | Quantity before rounding |
| --- | --- |
| AC at row i, column j | `64 × F(i,j) / (D(i,j) × N[i] × N[j])` for transformed block F |
| Luma DC | 4 × 4 Hadamard transform of the 16 block sums divided by `D(0,0)` |
| Cb or Cr DC | Twice the 2 × 2 Hadamard transform of the four block sums divided by `D(0,0)` |

A 4 × 4 DC sum has magnitude at most 4,080. One Hadamard pass raises
that bound to 16,320 and the second to 65,280. At QP 12 the DC factor
is 40, giving a maximum luma DC level of 1,632. The quantizer checks
every level against the [CAVLC writer's](putvlc.md) 2,048 magnitude bound.

The macroblock type signals whether any luma AC survives and whether
chroma contains no levels, DC only, or DC and AC. Emit luma DC even when
all levels are zero. A coded luma AC group contains all 16 blocks in
8 × 8 group order. Coded chroma DC includes both planes, followed by
all eight chroma AC blocks when required. Each plane keeps a separate
grid of neighboring nonzero AC counts for CAVLC. Uncoded AC counts are
zero. Intra16 luma DC uses the context of the first luma AC block.

## Rate and distortion

Each cell gives **bytes per picture / luma PSNR in dB**. Bytes include
start codes, headers and emulation prevention with IDR identifier zero.
The [128 × 128 images](../tests/encoder/frames.py) each occupy 24,576
raw bytes. PSNR uses peak 255 and the mean squared sample error on the
indicated plane. Exact means zero error. The [CSV](../benchmarks/residual.csv)
includes squared error sums and PSNR for all three planes plus the SHA-256
of each bitstream.

| QP | Neutral | Ramp | Mixed | Noise |
| ---: | ---: | ---: | ---: | ---: |
| 12 | 93 / exact | 1,341 / 52.760 | 4,228 / 51.646 | 29,641 / 50.308 |
| 18 | 93 / exact | 383 / 51.338 | 2,281 / 46.910 | 23,507 / 44.672 |
| 24 | 92 / exact | 270 / 50.959 | 361 / 45.369 | 18,294 / 38.851 |
| 30 | 92 / exact | 228 / 46.928 | 335 / 45.121 | 14,642 / 32.861 |
| 36 | 93 / exact | 178 / 41.303 | 261 / 43.889 | 11,490 / 27.010 |
| 42 | 93 / exact | 122 / 39.327 | 197 / 40.828 | 8,927 / 21.168 |
| 48 | 93 / exact | 107 / 37.211 | 164 / 36.488 | 6,261 / 15.630 |

For the mixed frame, moving from QP 18 to 24 saves 1,920 bytes for
1.541 dB of luma PSNR. At QP 12 the noise frame expands beyond its raw
size. These points describe the four synthetic inputs only.

The [two licensed crops](encoder.md#directional-measurements) previously
required 24,733 bytes each for exact coding. These [lossy trials](../benchmarks/photos.csv)
show the tradeoff for the same YUV data, again in bytes / luma dB.

| QP | China | Flower |
| ---: | ---: | ---: |
| 12 | 11,733 / 50.782 | 14,399 / 50.226 |
| 18 | 8,758 / 45.582 | 10,861 / 44.769 |
| 24 | 6,255 / 40.199 | 7,685 / 39.197 |
| 30 | 4,347 / 34.683 | 5,128 / 34.032 |
| 36 | 2,741 / 29.520 | 3,148 / 29.146 |
| 42 | 1,545 / 25.040 | 1,792 / 24.703 |
| 48 | 815 / 21.429 | 937 / 21.056 |

## Verification and reproduction

Rattle checks the four output identities for each 1-D butterfly, the
integer rounding bounds, sign and level bounds, legal prediction edges,
successful input geometry and output lengths. The contracts do not prove
the full 2-D traversal, syntax or reconstruction equivalence.

The [tests](../tests/residual/check.py) multiply direct transform matrices
and compare all signaled coefficients with an independent bit reader
through the slice trailing bits for single-macroblock pictures. They cover
every accepted QP, flat extremes and chroma AC with zero DC. Larger tests
exercise neighboring contexts and reconstruction feedback. The full
verification suite compares the decoded pictures with the encoder's
reconstructions using RattleAV and checks all 28 synthetic rate points.

To rebuild the two test drivers, compare every plane of all 85 IDRs with
both RattleAV and FFmpeg, and regenerate `build/residual.csv`, install
[the toolchain prerequisites](toolchain.md) and FFmpeg, then run
`bash benchmarks/residual.sh`. The command reports any difference
from the published CSV.
Use `bash benchmarks/residual.sh --photos` to also compare all 14 photo
encodes with both decoders and regenerate `build/photos.csv`. This optional
step uses scikit-learn 1.8.0 and FFmpeg 7.1.6 to reproduce the crops.
