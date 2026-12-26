# Control the bitrate of a timed H.264 stream

Use `timed::Encoder::with_rate(width, height, gop, timescale, bps)` for
a bounded Annex B byte budget. The [fixed-QP API](timed.md) remains
available. Both accept tightly packed progressive 8-bit YUV420 with
each dimension divisible by 16 from 16 through 128.

```rust
let mut e = timed::Encoder::with_rate(128, 128, 25, 90000, 800000)?;
let first = e.push(frame0, 0, 3600, false)?;
let second = e.push(frame1, 3600, 3600, false)?;
```

Each successful call returns one owned packet. Keep its timestamp and
duration alongside its bytes. Concatenate packets in decode order.
`qp` reports the selected slice QP and `filler_bytes` counts the entire
trailing filler NAL including its start code. A receiver that can accept
variable rate may omit that suffix. The target applies to the full stream
including headers, escaping and filler, before any container or network
overhead. No clock or HRD parameters are signaled in the bitstream.

## Limits and backpressure

- Choose 64,000–1,500,000 bit/s, a 32-bit timescale of at least 10 and 1–255
  pictures per GOP. Each duration must represent between 1/60 and 1/10
  of a second inclusive. Durations may vary. Use contiguous timestamps
  from zero, including across forced keyframes.
- The controlled SPS signals Constrained Baseline, Level 2.0. One slice
  per picture, one reference, no B pictures, no deblocking. The largest
  picture has 64 macroblocks. At 60 fps that is 3,840 macroblocks/s.
  The non-filler byte ceiling is 192 bytes per macroblock averaged over
  the picture, including any parameter sets. The complete access unit
  is at most 37,500 bytes.
- These limits stay within the Level 2 frame and processing ceilings
  of 396 macroblocks and 11,880 macroblocks/s. The controller uses a
  100 ms reservoir of at most 150,000 bits. It budgets below the
  2,000,000 bit/s video rate and 2,000,000 bit coded picture buffer
  bounds in [H.264 Annex A, Table A-1](https://www.itu.int/rec/T-REC-H.264).
  The reservoir models byte credit. Full Annex C HRD conformance remains
  outside the verification scope.
- Stop submitting frames while the sink is blocked. There is no queue,
  lookahead or delayed output. End the stream after writing the last
  packet. There is nothing to flush and no terminal padding adjustment.
- When no trial fits, `push` returns `Error::Unsupported` with the
  reference, rate state and clock unchanged. Retrying identical input
  with the same budget cannot help. Retry a simpler picture at that
  timestamp, or restart with a suitable rate or geometry. Highly
  textured frames can exceed the budget even at QP 48. The encoder
  never silently drops a picture.

## Allocation and measured size

The [controller](../src/rate.rt) starts with 50 ms of credit. For each
frame, add `bps × duration / (8 × timescale)` bytes, carrying the exact
division remainder. An IDR can use all available credit. A P picture aims
to spend the new allocation plus half any credit above the midpoint. Below
the midpoint it aims to replenish the deficit by up to one quarter of the
new allocation.

The [encoder](../src/timed.rt) tries at most seven settings, QP 12 through
48 in steps of six. IDRs start at 12. A P picture can improve by at most
one step from the previous QP. A stable PPS uses 26 and each slice signals
the signed difference. Trial encodes share the same prior reconstruction.
Choose the first to meet the goal and hard limits. Keep the first trial
within the hard limits in case every trial misses the goal. Measure the
actual escaped bytes because size can change nonmonotonically. Controlled
P pictures choose skip, motion or quantized intra. Disabling literal PCM
avoids the [high-QP expansion](timed.md#additional-motion-tests).

After subtracting the chosen bytes, spend any credit above the 100 ms
cap on a type 12 filler NAL. For 1–5 excess bytes, round up to the
six-byte minimum, charging the difference to credit. Only a successful
packet updates the encoder.

**Tolerance is ±5.1% over any consecutive complete packets spanning
at least two seconds.** Over such a window the byte count equals the
sum of new allocations plus initial credit minus final credit. The two
credits differ by at most `floor(bps / 80)` bytes. The fractional carry
adds less than one byte of error. At the lowest target, two seconds
represent 16,000 bytes, so the relative error is below 801/16,000.
Individual packets may be bursty. The caller is responsible for delivery
timing.

Rattle checks the per-step division identity, bounded remainder, credit
limit, legal padding size and conservation of bytes. The window bound
above follows by summing those identities. [Tests](../tests/timed/pacing.py)
recompute every prefix from absolute timestamps and check all qualifying
windows. They exercise variable durations, pans, cuts, forced IDRs,
rejected-frame retries, rate and duration boundaries, and a busy stream
with little padding. FFprobe checks the advertised profile and level.
RattleAV and FFmpeg independently decode from each IDR, including filler,
and compare all reconstructed samples.

## Measurements

Each trial encodes 50 frames at 128 × 128, 25 fps, with two 25-picture
GOPs. Pan moves two luma pixels per frame with wraparound. Cuts alternates
the [two licensed photos](encoder.md#directional-measurements) every five
pictures during the same pan. Noise independently replaces the top
quarter of every plane on each frame. The rest is flat gray.

Rates below are kbit/s for the complete stream and with only the filler
removed. PSNR in dB uses the aggregate mean squared error on each plane
against the source, with peak 255. FPS is measured encoder throughput.

| Clip | Target | Full | Without filler | Y dB | Cb dB | Cr dB | FPS | CPU ms/frame | Peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pan | 400 | 390.0 | 226.692 | 36.802 | 40.425 | 39.478 | 30.92 | 32.16 | 1744 |
| Pan | 800 | 780.0 | 378.384 | 47.316 | 49.029 | 48.516 | 55.58 | 17.94 | 1744 |
| Pan | 1200 | 1170.0 | 390.308 | 49.299 | 51.071 | 50.603 | 38.25 | 25.60 | 1744 |
| Cuts | 400 | 390.0 | 247.1 | 30.087 | 34.577 | 33.335 | 24.35 | 40.48 | 1744 |
| Cuts | 800 | 780.0 | 454.912 | 36.965 | 38.995 | 38.224 | 20.53 | 45.88 | 1744 |
| Cuts | 1200 | 1170.0 | 604.124 | 42.190 | 43.158 | 42.748 | 34.53 | 28.41 | 1744 |
| Noise | 400 | 409.92 | 409.92 | 24.495 | 31.375 | 31.468 | 15.67 | 61.81 | 1744 |
| Noise | 800 | 795.308 | 795.308 | 38.490 | 39.839 | 39.819 | 30.65 | 32.33 | 1744 |
| Noise | 1200 | 1192.22 | 1192.22 | 49.678 | 49.908 | 49.919 | 36.86 | 26.64 | 1744 |

Three of nine median throughputs fell below the 25 fps source rate on
this worker. Live encoding at that frame rate is not guaranteed.

All nine streams were within 2.5% of target. No noise run needed
filler. The 1,200 kbit/s pan reached the best permitted QP of 12 and
used 390.308 kbit/s for the actual stream before padding. Increasing
the target beyond that point mainly increases filler for this clip.
A short clip can finish with unused credit. The two photo clips
finished with a full reservoir, accounting for their 2.5% undershoot.

### Reproduction

With the [pinned toolchain](toolchain.md), GCC, FFmpeg and scikit-learn
1.8.0 installed, run the following commands from the repository root.
The first regenerates `build/rate.csv`. The second summarizes the
[published trials](../benchmarks/rate.csv) without the input photos.

```sh
bash benchmarks/rate.sh
python3 -B benchmarks/rate.py benchmarks/rate.csv
```

The [driver](../benchmarks/rate.py) checks RattleAV and FFmpeg against
every reconstruction from both IDRs before timing. Each timed process
must reproduce the complete validated stream. The table gives median
wall throughput and median CPU time across three runs in alternating
order, plus maximum peak RSS reported by Linux `wait4`. Each run includes
startup, reading the entire raw input into the test driver, encoding and
writing the Annex B stream. It excludes decoding and scoring. RSS covers
the whole driver, including its 50-frame input. The library retains only
one reference between calls.

The measurements used logical CPU 0 on an Intel Xeon Platinum 8573C
Linux x86-64 worker, GCC 14.2.0 with `-O2 -Wall -Wextra` for the
[launcher](../benchmarks/measure.c), and FFmpeg 7.1.6. Timings and
memory depend on the worker. These small frames do not establish
throughput at larger resolutions.
