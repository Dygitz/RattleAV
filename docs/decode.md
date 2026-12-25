# Decode a Baseline H.264 track to YUV420

[Build the commands](toolchain.md) on x86-64 Linux. Use a stable, local
MP4 and a new output name on a filesystem that supports linking Linux
`O_TMPFILE` files. FFmpeg with libx264 is optional for making this example.

```sh
ffmpeg -f lavfi -i testsrc2=s=640x360:r=25 -frames:v 30 -c:v libx264 \
  -profile:v baseline -refs 1 -bf 0 -g 15 -sc_threshold 0 -threads:v 1 demo.mp4
build/rattleprobe -show_streams demo.mp4
build/rattleav -i demo.mp4 -map 0:0 -c rawvideo demo.yuv >demo.jsonl
```

Use exactly one `-map 0:N`. N is the zero-based stream index among **all**
tracks in movie order. If audio comes first and video second, use `0:1`.
The command decodes only the selected video. There is no audio in the output.

For optional cropping, resizing and RGB24 output, see the [filter
guide](filters.md). The layout below describes the default command.

## Read the frames

Each frame is a succession of tightly packed 8-bit planes after deblocking
and cropping. For visible dimensions W × H, read W × H bytes of Y, then
W/2 × H/2 bytes of Cb, then the same number of Cr bytes. There are no
headers, padding, separators, rotation or color conversions. The example
produces 30 frames of 345,600 bytes each, totaling 10,368,000 bytes.

For this constant-rate example, play the file with the dimensions and
rate supplied explicitly.

```sh
ffplay -f rawvideo -pixel_format yuv420p -video_size 640x360 -framerate 25 demo.yuv
```

## Timing report

Standard output has one JSON object per frame in decode order. The
[packet timestamps](packets.md) preserve variable durations. The decoder
never inserts or drops frames to enforce a constant rate.

| Field | Meaning |
| --- | --- |
| `frame`, `stream` | Zero-based frame number and selected stream index |
| `track_id` | Numeric MP4 track identifier |
| `width`, `height` | Visible luma dimensions in pixels |
| `offset`, `bytes` | Start from byte zero of the **YUV output** and length of this frame |
| `timescale` | Selected track ticks per second |
| `dts`, `pts` | Signed decode and presentation times in ticks after supported edits |
| `duration` | Frame duration in ticks |
| `keyframe` | Boolean sync flag, true for an IDR |

For playback, use `pts / timescale` seconds and preserve the fraction
until scheduling. A frame lasting 3,003 ticks at 90,000 ticks per second
lasts exactly 1001/30000 seconds.

## Errors and publication

Use the report only after exit code 0. The shell opens and may truncate
the redirected file before launching the command. Choose a separate unused
report path. On error, stdout can already contain part or all of the report.

The [decoder](../copy/decode.rt) writes pixels into an unnamed file.
Only after decoding the whole track, flushing the report and syncing the
file does it [link the output](../copy/main.rt) at the requested name.
A bad final frame or failed write leaves no partial YUV file there.
An existing destination is never replaced. Exit codes are 2 for usage,
3 for I/O, 4 for malformed input and 5 for unsupported features or limits.

## Supported input

Use ordinary unfragmented MP4 with one `avc1` description on the selected
track, one SPS and one PPS. The [access reader](access.md) accepts
progressive 8-bit 4:2:0 Baseline and Constrained Baseline with CAVLC,
picture order count type 2 and no frame-number gaps. The [picture
decoder](picture.md) starts at an IDR and supports further IDRs and P
pictures with at most one reference. Coded dimensions are limited to
1920 × 1088, each encoded sample to 4 MiB and each picture to 256 NALs.
Multiple slices and cropped edges are supported.

A Baseline label alone is insufficient. B pictures, CABAC, interlacing,
multiple references, weighted prediction, alternate slice groups and
in-band parameter changes are outside this subset. See the linked guides
for the precise syntax and memory limits.

## Measurements

The [15 trials](../benchmarks/decode.csv) used one logical CPU on an AMD
EPYC 9V74 with temporary files on tmpfs. FFmpeg 7.1.6-0+deb13u1 and libx264
produced 30 frames of `testsrc2` per size at 25 fps, CRF 23, two slices,
one reference and an IDR every 15 frames.

| Visible size | Median frames/s | Highest peak RSS (KiB) |
| --- | ---: | ---: |
| 640 × 360 | 123.61 | 1,864 |
| 1280 × 720 | 24.79 | 5,704 |
| 1920 × 1080 | 12.36 | 11,592 |

After one warm-up per size, each of five fresh processes decoded the
whole clip. Wall time includes startup, input, YUV writes, reporting to
a pipe, sync and publication. Linux `wait4` reports process peak resident
memory, excluding the separate benchmark driver. The driver checks frame
counts and the complete file hash against FFmpeg outside the timed run.
The 1080p run fell well short of 25 fps. Content, storage and CPU affect
throughput, and longer files can require more metadata memory.

Reproduce from the repository root after building. Use a compiler for the
[measurement helper](../benchmarks/measure.c) and FFmpeg with libx264.

```sh
cc -O2 -Wall -Wextra benchmarks/measure.c -o build/measure
python3 -B benchmarks/decode.py >build/decode.csv
python3 -B benchmarks/decode.py benchmarks/decode.csv
```

The [CLI tests](../tests/test_decode.py) separately compare every frame's
three plane hashes with FFmpeg and check timestamps, dimensions and sync
flags against ffprobe. They exercise an audio-first file, variable frame
durations, two video tracks, independently constructed PCM and skipped
macroblocks, and multi-slice libx264 clips through 1080p.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated python3 -B tests/test_decode.py build/rattleav
```
