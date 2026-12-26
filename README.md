# RattleAV

**RattleAV** inspects local MP4 and WebM files, copies compressed tracks into new MP4s and decodes supported H.264 video to YUV or RGB and AAC-LC or FLAC audio to WAV. Both commands are written in [Rattle](https://github.com/anthropics/rattle), with contracts in AnTT.

- `rattleprobe` prints track metadata as JSON and seeks past media payloads. It reads MP4 movie headers at either end of a file and [VP9 and Opus tracks in WebM](docs/webm.md).
- [`rattleav`](docs/copy.md) copies all or selected H.264 and AAC-LC tracks without re-encoding. It also [decodes Baseline H.264](docs/decode.md), [packages fragmented MP4 as local HLS](docs/hls.md) and converts [AAC-LC](docs/extract.md) or [FLAC](docs/flac.md) to PCM16 WAV. Each operation requires a new destination.

[v0.1 preview notes](docs/preview.md) · [Probe compatibility](docs/rattleprobe-v0.1.md) · [Proof coverage](docs/proof-coverage.md) · [Benchmarks](benchmarks/README.md) · [Roadmap](ROADMAP.md)

## Try it

Use x86-64 Linux with AVX2. Allow 4 GiB of free temporary space for the commands or 7 GiB for the full test suite. Keep symlinks intact. Each build fetches a pinned 429 MiB toolchain unless you supply a [local archive](docs/toolchain.md). Both executables run without FFmpeg, ffprobe or Python.

```sh
git clone https://github.com/Dygitz/RattleAV.git
cd RattleAV
bash scripts/build.sh
build/rattleprobe --help
build/rattleprobe -show_streams input.mp4
build/rattleprobe -show_streams input.webm
build/rattleav -i input.mp4 -c copy output.mp4
```

## Copy streams

Choose an unused output name on a Linux filesystem that supports linking `O_TMPFILE` files. Keep the input unchanged during the copy. The [writer](docs/writer.md) checks all track headers and validates the selected tracks before publishing the complete file in one step. The output can have different offsets and interleaving, and the writer drops unrecognized metadata. See the [copy examples and exit codes](docs/copy.md).

The default copies all tracks. To select or reorder streams, repeat `-map 0:N` with distinct zero-based indices from `rattleprobe -show_streams`. This example copies the second stream first, then the first stream.

```sh
build/rattleav -i input.mp4 -map 0:1 -map 0:0 -c copy reversed.mp4
```

The [sample index](docs/index.md) finds each byte range. The [packet iterator](docs/packets.md) associates it with timestamps, duration and keyframe status.

To check a default all-track copy independently, install ffprobe and run the command below. The [round-trip guide](docs/roundtrip.md) explains the proof of sample order and payload preservation and which conditions the tests check.

```sh
python3 -B fixtures/roundtrip.py input.mp4 output.mp4
```

## Extract synchronized video and audio

Map one video and one audio stream in that order. This example assumes
video at index 0 and audio at index 1.

```sh
build/rattleprobe -show_streams input.mp4
build/rattleav -i input.mp4 -map 0:0 -map 0:1 -f sync pair
```

The new directory contains cropped `video.yuv`, edited `audio.wav` and a
`timeline.jsonl` index. The index gives the exact presentation interval
and matching WAV sample range for each frame. See [the timeline guide](docs/sync.md)
for gap handling and a reproducible flash and impulse example.

## Decode a video

Select one video by its zero-based stream index. For example, if stream 0
is a supported Baseline H.264 track, run the following with fresh filenames.

```sh
build/rattleprobe -show_streams input.mp4
build/rattleav -i input.mp4 -map 0:0 -c rawvideo output.yuv >frames.jsonl
```

The file contains cropped 8-bit Y, Cb and Cr planes in decode order.
Use the JSON lines for dimensions and exact frame times after a successful
exit. The [decoder guide](docs/decode.md) includes a sample input, format
limits and speed and memory measurements through 1080p.

To [crop, resize and convert to RGB](docs/filters.md) while decoding, give
the source matrix, range and chroma siting explicitly. This example assumes
a 640 × 360 video with limited-range BT.709 and centered chroma. Omit
`-rgb` and its value for planar YUV420 output.

```sh
build/rattleav -i input.mp4 -map 0:0 -c rawvideo -crop 10:6:620:348 -scale 310:174 -rgb bt709:limited:center small.rgb >small.jsonl
```

## Trim a video

[Trim one H.264 track](docs/trim.md) without re-encoding. The start must be a sync IDR picture and the end must fall on a sample boundary. Both times are exact decimal seconds. The end is excluded. This requires video without frame reordering.

```sh
build/rattleav -i input.mp4 -ss 1 -to 2.36 -c copy clip.mp4
```

## Join two videos

[Join compatible clips](docs/join.md) with one H.264 track each. Both must start with a sync IDR picture and use the same media clock, display settings and decoder configuration.

```sh
build/rattleav -i first.mp4 -concat second.mp4 -c copy joined.mp4
```

## Package local HLS

```sh
build/rattleav -i fragmented.mp4 -c copy -f hls presentation
```

Open `presentation/index.m3u8` in an HLS player. The [packager](docs/hls.md)
accepts one H.264 track with optional AAC-LC audio and requires an IDR picture at each fragment
boundary. Audio and video endpoints must stay within one AAC frame at every boundary. It copies the existing fragments without starting a server.

## Extract AAC audio

Use one `-map 0:N` to select an AAC-LC track by its zero-based stream
index. This example assumes the first track is video and the second is audio.

```sh
build/rattleprobe -show_streams input.mp4
build/rattleav -i input.mp4 -map 0:1 -c pcm_s16le audio.wav
```

The [extractor](docs/extract.md) preserves the sample rate and channel count.
It applies supported edits and shortened final packets once, including
encoder priming when signaled. The decoder accepts 32, 44.1 and 48 kHz
mono or stereo with 1,024 samples per block. See the
[syntax limits](docs/spectral.md) before choosing an input.

## Convert FLAC to WAV

```sh
build/rattleav -i input.flac -c pcm_s16le output.wav
```

The FLAC decoder accepts 16-bit mono and independent stereo with constant or verbatim subframes. Many FLAC files use prediction, which returns an unsupported-format error. Choose a new output name on a filesystem that supports the same atomic publication as MP4 copying. See the [FLAC guide](docs/flac.md) for limits, checksum coverage and a reproducible example.

## Inspect streams

To try a known input, install [FFmpeg with libx264 and AAC](fixtures/README.md), then run these commands from the repository root.

```sh
python3 -B fixtures/generate.py --local
build/rattleprobe -v error -show_format -show_streams -of json fixtures/generated/pair-front.mp4
```

The example has one second of video and stereo audio. The two clocks use different tick rates. Here is the output with whitespace added.

```json
{
  "streams": [
    {
      "index": 0, "id": "0x1", "codec_type": "video", "codec_name": "h264",
      "codec_tag_string": "avc1", "profile": "High", "level": 11,
      "width": 160, "height": 90, "time_base": "1/90000",
      "duration_ts": 90000, "duration": "1.000000"
    },
    {
      "index": 1, "id": "0x2", "codec_type": "audio", "codec_name": "aac",
      "codec_tag_string": "mp4a", "profile": "LC", "sample_rate": "48000",
      "channels": 2, "time_base": "1/48000",
      "duration_ts": 48000, "duration": "1.000000"
    }
  ],
  "format": {
    "filename": "fixtures/generated/pair-front.mp4", "nb_streams": 2,
    "format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "1.000000"
  }
}
```

### WebM files and fields

Use a finite WebM segment with VP9 video or mono or stereo Opus audio, or both. The [WebM guide](docs/webm.md) lists the supported fields and size limits. The probe reports track numbers as hexadecimal IDs and derives each time base from the segment clock. It omits WebM durations.

### MP4 files and fields

Use a seekable, unencrypted, non-fragmented MP4 with local media. The probe accepts multiple [H.264](docs/avc.md) and [AAC-LC](docs/aac.md) tracks in any order. Select one or both sections. Each selector validates every track. Use `--` before a path beginning with a dash.

| Section | JSON fields | Meaning |
| --- | --- | --- |
| `-show_format` | `filename`, `nb_streams`, `format_name`, `duration` | Original path, track count, demuxer name and movie seconds |
| `-show_streams` | `index`, `id`, `codec_type`, `codec_name`, `codec_tag_string`, `profile` | Array index follows movie order. The hexadecimal track ID comes from the file. |
| Each stream | `time_base`, `duration_ts`, `duration` | Seconds per tick, integer ticks and seconds to six decimal places |
| Video | `width`, `height`, `level` | Cropped pixels before rotation and H.264 level code |
| Audio | `sample_rate`, `channels` | Rate as a decimal string and channel count as an integer |

Unknown durations are omitted. A known zero stays zero. [Declared movie timing](docs/timing.md) can differ from ffprobe on [short audio files](fixtures/README.md#when-movie-and-stream-durations-differ). Probing does not validate every compressed packet.

### Probe errors

For an input error, stdout stays empty and stderr receives one diagnostic.

| Exit | Category | Example |
| ---: | --- | --- |
| 2 | Usage | Missing selector or repeated flag |
| 3 | I/O | File missing or unreadable |
| 4 | Malformed | Truncated box or duplicate track ID |
| 5 | Unsupported | Fragmented movie, subtitle track, URL or unsupported edit list |

## Media libraries

The [fragmented MP4 reader](docs/fragments.md) returns packet byte ranges,
timestamps and sync flags by track. Call `fragments::read` for a joined file or
`fragments::read_segments` for separate initialization and media files.
The probe and MP4-to-MP4 copy commands still require unfragmented MP4.

The [AAC-LC spectral reader](docs/spectral.md) pairs each MP4 packet with
quantized mono or stereo coefficients, window groups and scalefactors.
The [AAC-LC decoder](docs/synthesis.md) reconstructs 1,024 PCM16 samples
per channel per packet, carrying the overlap between successive windows.

The [Baseline H.264 access reader](docs/access.md) streams compressed
pictures from MP4. The [picture decoder](docs/picture.md) uses
[CAVLC](docs/cavlc.md), [inverse transforms](docs/transform.md), prediction
and deblocking to reconstruct IDR and single-reference P pictures. It supports multiple
slices, crop offsets and coded sizes through 1920 × 1088.

The earlier [Annex B experiment](docs/intra.md) accepts a single Annex B IDR picture
in a small Constrained Baseline subset. `intra::decode` returns 8-bit Y, Cb
and Cr planes at 4:2:0 sampling for pictures up to 128 × 128 pixels.

The [experimental intra encoder](docs/encoder.md) accepts one such picture
with dimensions divisible by 16. It can try DC, horizontal and vertical
prediction with exact reconstruction or an eight-unit error limit,
falling back to literal samples. See the [mode comparisons](docs/encoder.md#directional-measurements)
before choosing a mode. The Annex B experiment and intra encoder are library APIs.

The [quantized encoder](docs/residual.md) writes full luma and chroma
residuals for Intra16×16 pictures at QP 12–48. It returns the reconstructed
planes alongside the bitstream. See the [rate and distortion results](docs/residual.md#rate-and-distortion)
for seven settings on the same inputs.

The [timed encoder](docs/timed.md) accepts successive 16-aligned YUV420
frames up to 128 × 128. It returns an Annex B packet with separate timing
metadata for each frame. The library supports forced keyframes and P
pictures with one reference and bounded motion search. The [bitrate controller](docs/rate.md)
targets 64–1,500 kbit/s and reports padding separately. MP4 encoding
remains on the [roadmap](ROADMAP.md).

The [shared layouts](docs/layout.md) check byte offsets for interleaved PCM,
packed grayscale, RGB and RGBA images, and planar YUV 4:2:0.
The [crop API](docs/crop.md) selects a zero-copy 4:2:0 view with an even
origin, including odd-sized rectangles on padded source planes.
The [bilinear resizer](docs/resize.md) scales all three planes of a full
frame or crop into tightly packed YUV420 using fixed-point weights.
The [color converter](docs/color.md) maps between YUV420 and RGB24.
Callers supply the matrix (BT.601 or BT.709), range and chroma siting.

The [2× downscaler](docs/scale.md) halves a Gray8 plane with a 2 × 2 box
filter. Its scalar and SIMD paths use the same rounding rule, including
odd edges. See the [same-CPU benchmark](docs/scale.md#same-cpu-throughput).

The [WAV reader and writer](docs/wav.md) handle mono and stereo 16-bit
little-endian PCM. The reader borrows the input samples and the writer
returns a new RIFF file.

The [PNG decoder](docs/png.md) returns packed RGB or RGBA pixels from
non-interlaced 8-bit truecolor images. It supports all five scanline
filters and includes a [bounded zlib decoder](docs/inflate.md).

The PNG decoder is a library API. The FLAC and AAC commands share the WAV header writer.

## Proofs, tests and performance

```sh
python3 -B fixtures/test_compare.py
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
python3 -B fixtures/compare.py build/rattleprobe
```

The [proof map](docs/proof-coverage.md) links byte bounds, cursor progress and exact rounding to their contracts. JSON output, error handling and agreement with ffprobe are tested on examples. Library callers can obtain a typed report through [`probe::read`](src/probe.rt) independently of [JSON formatting](src/json.rt).

On four warm two-track files, fresh rattleprobe processes took 0.52–0.56 ms at the median. Startup accounts for much of the difference from ffprobe. See the [machine, inputs, p95, memory and raw measurements](benchmarks/README.md) before generalizing.

## License

RattleAV’s original code, documentation and proofs are [MIT licensed](LICENSE). The [preview notes](docs/preview.md#distribution-and-notices) describe the separate build and reference tools.
