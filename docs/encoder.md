# Encode one H.264 intra picture

The [encoder](../src/encoder.rt) takes one tightly packed 8-bit YUV 4:2:0
image. Pass Y, Cb and Cr in that order, without stride padding. Width and
height must each be multiples of 16 from 16 through 128. A 32 × 16 picture
takes 512 luma bytes and 128 bytes per chroma plane. A short plane, trailing
byte or unsupported dimension fails before encoding.

Call `encoder::encode(input, width, height, mode)` to obtain an Annex B byte
vector. Each result contains its own SPS, PPS and IDR slice. The encoder
targets the [intra decoder's syntax subset](intra.md), including the
Constrained Baseline level 1 header, CAVLC, QP 48, no deblocking, no cropping
and no VUI. It writes one progressive picture with no dependencies on other
pictures. This experiment does not enforce a level-specific bitrate or
buffer model, time the pictures, or create a continuous video stream.

For full AC and DC coding at a configurable QP, use the
[quantized IDR encoder](residual.md) with the general picture decoder.

## Modes

- `Mode::Pcm` encodes each macroblock as I_PCM. It aligns the bit writer
  with zeroes and writes all 256 luma samples and both 64-sample chroma
  blocks. Decoding must recover every source byte. The slice has syntax
  overhead and can expand further when inserting emulation prevention bytes.
- `Mode::Adaptive` tries Intra16×16 DC prediction for luma and DC prediction
  for chroma. It uses the already reconstructed edges, including edges of
  earlier PCM blocks. It permits only the luma DC coefficient at scan
  position zero, with level −1, 0 or +1. It falls back to I_PCM if **any**
  sample in the proposed Y, Cb or Cr block differs from the source by more
  than 8. The error threshold fixes a quality limit without setting a target bitrate.

- `Mode::Exact` tries DC, horizontal and vertical prediction, in that
  order, skipping unavailable directions. It requires zero error.
- `Mode::Directional` runs the same search with an eight-unit maximum
  absolute error for every sample in every plane.

Both searches minimize squared error among candidates meeting the limit.
They try luma levels 0, +1 and −1 in each direction and choose one chroma
mode for Cb and Cr together with no correction. Ties keep the first
choice. If either part fails, the entire macroblock uses PCM.

Pass a mutable array of seven `Cost` values as the last argument to
`encode_with_costs` to collect search statistics. The slots are vertical,
horizontal and DC for Y, then DC, horizontal and vertical for paired chroma,
then PCM. Each records trials, trials within the limit, total squared error
over all trials and the number selected. Each available luma mode gets
three trials. PCM is always viable at zero distortion. The two original
modes leave the search counters at zero.

The encoder initializes the reconstruction buffer with the source samples.
It reads the unmodified current block and the reconstructed top and left
edges. A predicted block replaces its source samples only after the entire
candidate passes. On a fallback the source samples remain intact. This
prevents drift when one block's approximation feeds the next prediction.

## Adaptive DC transform and mode choice

Only the constant component of each 4 × 4 integer transform contributes.
Its weights are all one. The encoder adds four row sums for each subblock,
then combines the 16 DC values to obtain the luma sample sum `S`. The
unscaled DC residual is `S − 256p` for predictor `p`. Moving the constant
term into the decision thresholds avoids signed subtraction and intermediate
rounding. Each row sum is at most 1,020, each subblock sum at most 4,080
and the full sum at most 65,280.

For a constant reconstruction `v`, the sum of squared errors equals the
sum of squared source samples plus `256v² − 2Sv`. Compare the three
available reconstructions using integer midpoints.

| Condition | Level | Reconstructed luma |
| --- | ---: | --- |
| `S < 128 × (p + low)` | −1 | `low = max(0, p − 10)` |
| `S > 128 × (p + high)` | +1 | `high = min(255, p + 10)` |
| Otherwise, including ties | 0 | `p` |

For example, a predictor of 128 and 256 samples of 133 are exactly midway
between 128 and 138. The encoder chooses level 0. Increasing just one
sample to 134 changes the decision to +1. The [reference](../tests/encoder/check.py)
evaluates all three squared errors directly.

## Verification

The contracts prove the exact sums and bounds of the two four-input
transform stages, all three quantizer decisions including clipping and ties,
and accepted frame dimensions and buffer lengths. The proof does not show
that the traversal visits each sample once or that the serialized bits
reconstruct the selected block. Tests check those properties and the
eight-unit sample limit.

The directional search and decoder share prediction and reconstruction.
The `intra::edge` contract gives the exact sample at each available edge
offset. For a side of 16 (Y) or 8 (chroma), [neighbors](../tests/encoder/specs/Lib.antt)
proves the two buffers yield the same reads given equality above the
block row and to the left within that row. Unvisited samples may differ.
The companion `paint` proof shows how writing the same reconstruction
establishes agreement at one index while preserving other agreements.
Traversal and bitstream tests check the premises across whole pictures.

Run the following from the repository root using the
[toolchain prerequisites](toolchain.md). The second command adds comparisons
with the local FFmpeg H.264 decoder.

```sh
bash benchmarks/encoder.sh
python3 -B tests/encoder/check.py build/encoder --local
```

The [test driver](../tests/encoder/main.rt) accepts
`INPUT.yuv WIDTH HEIGHT pcm|adaptive|exact|directional REPETITIONS` and emits just the final
access unit on stdout. `--decode INPUT.h264` invokes the RattleAV decoder.
Use `stats` or `exact-stats` for directional or exact output with costs on stderr.
The tests compare all 116 outputs with the independent Python mode search
and [syntax generator](../tests/intra/inputs.py). They compare every
reconstructed byte with the reference picture and, when enabled, FFmpeg.
Cases include both sides of each midpoint, saturation, fallback at error
9, escaped start codes, non-square pictures and the
[benchmark inputs](../tests/encoder/frames.py).

## Measurements

The adaptive mode reduced the ramp from 24,733 to 8,197 bytes and the
mixed image to 13,187 bytes. Both lost some luma detail. The chroma planes
were byte-exact on these four inputs. Other inputs can lose chroma detail
under the same eight-unit limit. The noisy image took the PCM fallback
throughout, producing exactly the same bytes as PCM with extra CPU work.

The [fixed inputs](../tests/encoder/frames.py) are 128 × 128 pixels.
Neutral is flat gray. Ramp is a diagonal luma gradient. Mixed has colored
quadrants with patches of texture. Noise uses a deterministic sequence in
all three planes. Each source contains 24,576 raw bytes.

| Input | Mode | Bytes | Equivalent kbit/s | Max error | Y PSNR in dB | CPU µs/picture | Peak KiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Neutral | PCM | 24,733 | 4,946.6 | 0 | Exact | 71.19 | 424 |
| Neutral | Adaptive | 93 | 18.6 | 0 | Exact | 131.16 | 296 |
| Ramp | PCM | 24,733 | 4,946.6 | 0 | Exact | 68.33 | 424 |
| Ramp | Adaptive | 8,197 | 1,639.4 | 8 | 39.539 | 127.40 | 296 |
| Mixed | PCM | 24,733 | 4,946.6 | 0 | Exact | 73.88 | 424 |
| Mixed | Adaptive | 13,187 | 2,637.4 | 6 | 41.721 | 115.48 | 296 |
| Noise | PCM | 24,733 | 4,946.6 | 0 | Exact | 72.40 | 424 |
| Noise | Adaptive | 24,733 | 4,946.6 | 0 | Exact | 94.14 | 424 |

Byte counts include Annex B start codes, parameter sets, slice headers and
escaping. The rate column multiplies the complete byte count by 8 and a
hypothetical 25 pictures per second, divided by 1,000. It does not imply
a playable sequence or level compliance at this rate. Maximum absolute
error covers all three planes. Exact means every byte in that plane
matched. Otherwise PSNR is `10 log10(255² / mean squared error)` per
plane. Compare speed at like quality and rate only. Noise provides one
such comparison, with identical output and about 30% higher CPU cost in
adaptive mode. These synthetic images do not predict camera footage.

### Reproduce the measurements

After the build above, use a C compiler for the [launcher](../benchmarks/measure.c)
and FFmpeg for the second decoder. The [measurement script](../benchmarks/encoder.py)
first encodes each input once, checks its reconstruction with both decoders
and keeps its bitstream. Each subsequent batch must match that stream.
The second command summarizes the [published trials](../benchmarks/encoder.csv).

```sh
python3 -B benchmarks/encoder.py > build/encoder.csv
python3 -B benchmarks/encoder.py benchmarks/encoder.csv
```

This run used logical CPU 0 on an AMD EPYC 9V74 Linux x86-64 worker,
the [pinned Rattle build](toolchain.md), GCC 14.2.0 with `-O2 -Wall -Wextra`
for the launcher and FFmpeg 7.1.6-0+deb13u1 with one decoding thread.
The single-threaded encoder ran seven batches of 512 encodes per case,
reversing case order on alternate passes. Inputs were warm in the file
cache. Each batch launched a fresh process, read the input once and wrote
only the final picture. Linux `wait4` measured child user plus system CPU
time and peak resident memory. The table uses the median CPU time per
picture and largest batch peak. Startup, input and output costs are
amortized across 512 pictures. Decoder and scoring costs are excluded.
The CSV includes elapsed wall time and each encoded output's SHA-256.

## Directional measurements

At identical, byte-exact quality, directional prediction saved about 87%
on the two stripe patterns and nothing on either photo. It also used
substantially more CPU than writing literal samples. Each cell below
reports **bytes / CPU µs per picture / peak KiB**. The last column counts
literal blocks out of 64 in exact mode.

| Input | PCM | Exact search | Fallbacks |
| --- | ---: | ---: | ---: |
| Neutral | 24733 / 99.1 / 388 | 93 / 6412.5 / 260 | 0 |
| Ramp | 24733 / 87.5 / 388 | 24733 / 3767.0 / 388 | 64 |
| Mixed | 24733 / 90.8 / 388 | 24733 / 3811.9 / 388 | 64 |
| Noise | 24733 / 91.2 / 388 | 24733 / 3584.0 / 388 | 64 |
| Horizontal | 24837 / 100.2 / 388 | 3186 / 3749.5 / 260 | 8 |
| Vertical | 24733 / 89.5 / 388 | 3178 / 3673.0 / 260 | 8 |
| China | 24733 / 86.5 / 388 | 24733 / 3585.2 / 388 | 64 |
| Flower | 24733 / 84.8 / 388 | 24733 / 3498.3 / 388 | 64 |

Allowing eight units of error reduced China to 20,501 bytes (53 fallbacks,
48.173 dB luma PSNR). Flower still used 64 literal blocks. The
[raw trials](../benchmarks/modes.csv) include all three modes, per-plane
quality, mode costs, hashes and resource measurements. Compare these
lossy results separately because the error cap allows different PSNRs.

The [driver](../benchmarks/modes.py) uses the four synthetic inputs above,
two stripe patterns and fixed 128 × 128 crops at (256, 148) converted by
FFmpeg to YUV420. It checks the JPEG hashes locally. The images come from
[scikit-learn 1.8.0](https://github.com/scikit-learn/scikit-learn/blob/1.8.0/sklearn/datasets/images/README.txt)
under [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/).
[China](https://www.flickr.com/photos/danielbuechele/6061409035/) is
credited to danielbuechele. The package also names danielbuechele for
[Flower](https://www.flickr.com/photos/vultilion/6056698931/) and links
to Vultilion. Neither photo is included in this repository.

After the build above, run the first command with scikit-learn 1.8.0
installed to repeat the experiment. The second summarizes the published
trials without the images.

```sh
python3 -B benchmarks/modes.py > build/modes.csv
python3 -B benchmarks/modes.py benchmarks/modes.csv
```

This run used CPU 0 on an Intel Xeon Platinum 8573C Linux worker with
GCC 14.2.0 and FFmpeg 7.1.6. Each case used five batches of 32 encodes
with alternating order and the same median CPU and maximum RSS convention
as above. The driver checks every output against both decoders and checks
the search output and counters against an independent Python implementation.
