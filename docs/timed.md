# Encode a timed H.264 sequence

This page describes fixed-QP operation. For a target in bits per second,
use the [bitrate controller](rate.md) with the same packet interface.

The [sequence encoder](../src/timed.rt) accepts one tightly packed YUV420
picture per call, in Y, Cb, Cr order. Use progressive 8-bit input with
dimensions divisible by 16 from 16 through 128 on each axis. Choose a
fixed intra QP from 12 through 48, a maximum GOP length of 1–255 pictures
and a positive 32-bit timescale. All pictures use a single slice with
CAVLC, one active reference, picture order count type 2 and no deblocking.

```rust
let mut e = timed::Encoder::new(48, 32, 30, 25, 90000)?;
let first = e.push(frame0, 0, 3003, false)?;
let second = e.push(frame1, 3003, 3003, false)?;
let cut = e.push(frame2, 6006, 3003, true)?;
```

## Clock and lifetime

Every accepted input returns one owned `Packet`. Concatenate `bytes` in
order for Annex B. The caller retains the timing fields separately.
The elementary stream has no VUI clock. The first PTS is zero and each
subsequent PTS is the prior PTS plus its positive 32-bit duration.
Gaps, overlaps and overflow past the 64-bit exclusive end are errors.
DTS equals PTS. Variable durations are valid. For example, 3,003 ticks
on the 90,000 Hz clock give exactly 1001/30000 seconds.

The first picture, a forced keyframe and the first picture beyond the
maximum GOP length each start a fresh [quantized IDR](residual.md).
Each carries SPS and PPS, resets the four-bit frame number to zero and
alternates the IDR picture ID between zero and one. A request takes
effect on the associated picture and restarts the interval. A GOP of
one encodes only IDRs. P pictures increment the frame number modulo 16.
A wrap does not discard the reference.

A successful call replaces the sole decoded reference. Borrow it via
`reconstruction()` until the next push. A rejected frame changes neither
the reference nor the clock. Retry at the same timestamp. There is no
lookahead, reorder queue, or delayed packet to flush. A consumer can
pause between calls. Packet size is capped at 65,536 bytes.

## P picture decisions

For each 16 × 16 luma block and its two 8 × 8 chroma blocks, visit
candidates in this order. Compare the sum of squared sample errors on
all three planes plus **four times the estimated syntax bits**. Keep
the first candidate in a tie.

1. P_Skip uses the inferred vector and zero estimated bits.
2. Explicit P_L0_16x16 searches all 25 combinations of −4, −2, 0, 2
   and 4 luma pixels on each axis, in row order. Count one bit for the
   macroblock type, the signed Exp-Golomb lengths of both vector
   differences and one bit for a zero coded block pattern.
3. Intra16×16 uses the [quantized IDR transform](residual.md) at the
   configured QP. Count the actual macroblock bits including the P-slice
   type offset and CAVLC residuals. Score the reconstructed samples.
4. I_PCM has zero distortion and costs nine bits for the type plus
   3,072 literal sample bits.

The estimate omits skip-run lengths, alignment, headers and emulation
prevention. The rate estimate is used only for mode choice. Skip and
explicit motion use no residual. When motion costs at most 32, skip the
intra trial because even the shortest Intra16×16 syntax takes at least
eight bits. Otherwise evaluate intra in a temporary bitstream with copies
of the partial reconstruction and the nonzero coefficient counts. Only
the winning mode updates those buffers. A PCM neighbor contributes 16 to
the coefficient context. Motion blocks contribute zero.

The per-packet `counts` report skip, explicit motion, quantized intra and
PCM counts on P pictures, and zeros on IDRs. Abrupt changes on highly
textured input can still require many literal blocks.
Fixed-QP operation does not enforce rate, buffer or level limits.

The [decoder's vector selector](../src/motion.rt) supplies both the skip
vector and the predictor for explicit differences. Left, top and top-right
neighbors are drawn from the current slice, substituting top-left at the
right edge. The search grid aligns to whole chroma pixels. Vectors stay
within ±16 quarter-luma units on each axis. Samples outside the reference
replicate its nearest edge. Motion always uses the previous
reconstruction, including quantization error.

## Verification

The clock contract checks continuity and exact non-wrapping advancement.
Contracts bound the search grid, signed vector code, clamped reference
coordinates, linear offsets and squared sample errors. The implementation
checks reference and destination accesses. Mode choice and decoder agreement
are tested on concrete inputs.

Run `RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh`
after [generating fixtures](toolchain.md). The [test](../tests/timed/check.py)
compares every reconstructed Y, Cb and Cr byte with the RattleAV decoder
and, with fixtures enabled, FFmpeg. Each decoder starts fresh at each IDR
and runs through the entire remaining sequence. RattleAV reads a temporary
MP4 wrapper that supplies the parameter sets, sample boundaries and sync
flags. FFmpeg reads the original Annex B directly. The test checks packet
timestamps separately before wrapping.

The seven sequences contain 300 pictures and 16 IDRs. Cases cover abrupt
cuts, both search extremes, nonzero inferred motion, mixed macroblock
modes, a tie at the PCM decision threshold, consecutive forced IDRs,
frame-number wrap, a full 255-picture GOP, variable durations and PTS beyond
32 bits. The 128 × 128 case checks that 64 skipped blocks reproduce a quantized
reference exactly, that 64 intra blocks compress a cut to black and that
64 literal blocks survive emulation prevention.
Invalid configurations and rejected input retries exercise the state
transition rules.

## Additional motion tests

The [optional run](../benchmarks/sequences.py) shifts noisy frames at
five sizes, injects pixel changes and requests a keyframe on frame
index six. It also moves the [licensed crops](encoder.md#directional-measurements)
with a cut from China to Flower. Run `bash benchmarks/timed.sh` with the
same photo prerequisites to check the [published counts](../benchmarks/timed.csv).
Both decoders matched all 298 pictures across 31 sequences including
independent starts at all 62 IDRs. The byte totals include parameter
sets and headers. Mode totals count only P-picture macroblocks.

The eight-picture photo sequence took 23,545 bytes at QP 24 and
49,452 bytes at QP 42. The higher QP made some intra trials too
distorted to win at the fixed cost per bit. The number of literal
blocks rose from zero to 119. Raising QP alone cannot guarantee
a smaller stream.
