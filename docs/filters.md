# Filter a video during decoding

Use the [Baseline H.264 decoder](decode.md) to extract one raw video stream.
Filters run in the same process, without intermediate files or external tools.
For the 640 × 360 demo in the decoder guide, try the following commands with
new output names. The second example explicitly treats the source as limited
range BT.709 with centered chroma. Choose settings appropriate to your source.

```sh
build/rattleav -i demo.mp4 -map 0:0 -c rawvideo -crop 10:6:620:348 -scale 310:174 small.yuv >small.jsonl
build/rattleav -i demo.mp4 -map 0:0 -c rawvideo -crop 10:6:620:348 -scale 310:174 -rgb bt709:limited:center small.rgb >rgb.jsonl
ffplay -f rawvideo -pixel_format rgb24 -video_size 310x174 -framerate 25 small.rgb
```

Each RGB frame here is 161,820 bytes. Thirty frames take 4,854,600 bytes.
For variable-rate material, schedule frames using the report instead of
assuming a playback rate. Raw pixels contain neither audio nor timestamps.

## Options

Place each option at most once between `-c rawvideo` and the output path.
Processing always follows the order below, regardless of argument order.

| Option | Effect |
| --- | --- |
| `-crop X:Y:W:H` | Select a [rectangle](crop.md) in visible pixels after the H.264 display crop. The origin is zero-based from the top left. Both coordinates must be even. The entire positive rectangle must fit. |
| `-scale W:H` | [Resize](resize.md) the selection or full frame with bilinear interpolation at pixel centers. Give both dimensions. There is no automatic aspect correction. |
| `-rgb MATRIX:RANGE:SITING` | Convert the resulting YUV420 to packed RGB24. Supply `bt601` or `bt709`, `limited` or `full`, and `center` or `left`. These describe the source. No metadata is inferred. |
| `-scalar` | With `-scale`, disable the exact half-size SIMD path for comparisons. |

Dimensions are decimal pixels. Output must fit 4,096 per axis and 8,847,360
pixels in total. YUV420 accepts odd sizes. RGB conversion requires even
input and output extents on **each axis being resized**. Horizontal
resizing with RGB output also requires centered chroma. For example, a
14 × 14 crop can become 7 × 7 YUV420, but a request to also convert that
resize to RGB fails. These restrictions prevent claiming a [chroma
phase](color.md) that independent plane resizing cannot preserve. A
YUV-only resize operates on each plane's grid and supplies no new siting tag.

The command rejects incompatible options and geometry before writing
frames or timing records. It never replaces a file. As with unfiltered
decoding, a later input or I/O failure can leave a partial stdout report
but no newly published pixel file. Use the report only after success.
Shell redirection opens the report separately.

## Frame layout and timing

For filtered runs, `pix_fmt` is `yuv420p` or `rgb24`. The latter also
reports `source_matrix`, `source_range` and `source_siting`. Without options
the existing [report](decode.md#timing-report) stays unchanged. Width,
height, byte length and offset describe the output. Stream and track
identifiers, decode order, signed DTS and PTS, timescale, duration and
keyframe flags come from the selected input. No frame is duplicated or
dropped by the filters.

- YUV420 has `W × H` Y bytes followed by Cb then Cr. Each chroma plane
  takes `ceil(W / 2) × ceil(H / 2)` bytes.
- RGB24 has `3 × W × H` bytes in R, G, B order. Both formats use tight
  top-to-bottom rows.

The decoder retains its single reference picture. The filter borrows the
visible frame and uses a zero-copy crop view. It reuses one output-sized
YUV buffer and, for RGB, one packed buffer across the stream. A crop-only
request copies active rows directly. Pixel storage is independent of frame
count. Packet metadata can grow with the length of the input.

## Verification

When both dimensions of **every** plane halve exactly, bilinear centers
fall halfway between pairs. The combined weights are ¼ each, so the
[SIMD kernel](scale.md) can use `floor((a + b + c + d + 2) / 4)`.
Other ratios use the scalar Q12 resizer. The CLI build shares the
kernel's lane proof with the scale suite, substituting the target crate
name for the generated goals. The [pipeline](../copy/filter.rt) checks
row and slice bounds and verifies the final byte count and offset.

The [CLI tests](../tests/test_filter.py) compare scalar and automatic
output, including all 16 chroma tail lengths on rows with excluded bytes
at both ends. They check a variable-duration, audio-first MP4 against
FFmpeg pixels followed by independent rational resize and color models,
and check timing against ffprobe. They also cover signed composition
offsets, odd crops, invalid options and a malformed final picture.

## Measurements

The [benchmark](../benchmarks/filters.py) decodes 30 frames of 640 × 360
`testsrc2` at 25 fps, crops to 620 × 348 at (10, 6), halves to 310 × 174
and converts to RGB24 with the explicit settings above. Input uses
libx264 Baseline at CRF 23, two slices, one reference, no B pictures and
an IDR every 15 frames. Results include parsing, decode, filtering, pixel
and timing writes, syncing and publication.

| Path | Median frames/s | Median CPU ms per clip | Highest peak RSS (KiB) |
| --- | ---: | ---: | ---: |
| Automatic | 83.41 | 358.351 | 2,372 |
| Scalar | 78.24 | 380.858 | 2,372 |

Both paths produced identical bytes across all [ten trials](../benchmarks/filters.csv).
Against a separate FFmpeg decode followed by Python 2 × 2 means and a
floating-point BT.709 matrix, the maximum absolute RGB channel difference
was **2** and RGB PSNR was **60.50 dB** across the sequence. The reference
keeps fractional YUV values until RGB rounding. RattleAV rounds the scaled
YUV planes to bytes first. This measures filter rounding on the decoded
source. The score uses the pooled squared error
over all channels and a peak of 255.

One logical CPU on an Intel Xeon Platinum 8573C, Debian 13.7, tmpfs,
FFmpeg 7.1.6, Python 3.12 and GCC 14.2. Each path had one warm-up, then
five fresh processes in alternating order. The [launcher](../benchmarks/measure.c)
uses monotonic wall time and Linux `wait4` for child user plus system CPU
and peak resident memory. Reference generation and comparisons run outside
the timer. CPU contention and storage can affect the results.

After [building](toolchain.md), use these commands on Linux with FFmpeg
and libx264. The final command summarizes the checked-in trials.

```sh
cc -O2 -Wall -Wextra benchmarks/measure.c -o build/measure
TMPDIR=/dev/shm python3 -B benchmarks/filters.py >build/filters.csv
python3 -B benchmarks/filters.py benchmarks/filters.csv
```
