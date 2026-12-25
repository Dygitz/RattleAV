# AAC-LC to PCM16

## Acceptance criteria

The acceptance limits for the generated fixtures are a maximum absolute
difference of two PCM16 counts from FFmpeg 7.1.6-0+deb13u1's default
floating-point AAC decoder and at least 75 dB signal-to-noise ratio on
nonquiet signals. Silence must be exact, including silent channels.
Compare every output sample in decode order, including codec priming and
the last complete block, before edits.

## Decode successive blocks

Create one [`synthesis::Decoder`](../src/synthesis.rt) per audio stream
with `Decoder::new()?`. Starting with the first [spectral frame](spectral.md),
call `decoder.next(&unit.frame)?` exactly once for every access unit in
decode order. Each successful call returns 1,024 signed 16-bit samples per
channel, interleaved left then right for stereo. Overlap starts at zero.
Do not append an extra block at EOF or discard an initial block here.
The container timeline determines which samples to keep.

A decoder keeps its channel count, previous window sequence and shape,
and a 1,024-sample overlap buffer for each channel. It also stores
rotation and window tables. An error makes all further calls return
`Error::Failed`. Create a fresh decoder and replay earlier frames to
rebuild the correct state.

## Reconstruction

1. For coefficient `q` and scalefactor `s`, reconstruct
   `q × cbrt(abs(q)) × 2^((s-100)/4)`. The integer cube root has 28
   fractional bits. The four quarter-power factors have 30. Spectral
   and overlap values retain 20 fractional bits in PCM16 units.
2. Mid/side bands give `L=M+S` and `R=M-S`. Intensity bands derive
   the right signal from the left with gain `2^(-position/4)`. Book 14
   inverts the sign. An explicit mid/side flag reverses that choice.
3. For N spectral lines, rotate the input by `πk/(2N)`, zero-pad it to
   2N and take a positive-sign radix-2 FFT. At sample i, rotate bin
   `j=(i+N/2)` modulo 2N by `π(j+1/2)/(2N)` using the unwrapped j.
   Divide its real part by N. This evaluates the inverse MDCT in
   `O(N log N)` time for N equal to 1,024 or 128.
4. Apply sine or Kaiser-Bessel derived windows, using the previous
   shape on the first rising half and the current shape thereafter.
   Long and short KBD parameters are 4 and 6. Eight short transforms
   start at offset 448 and advance by 128. Sum the overlapping regions.
5. Add the previous tail to the first 1,024 values. Round to nearest
   with ties toward positive infinity, saturate to −32,768 through
   32,767 and retain the second half for the next call.

The initial sequence is long with sine shape. After a long or stop
sequence, accept long or start. After start or short, accept short or
stop. A transition window pads the short half with 448 zeros and 448
ones so adjacent half lengths match.

## Perceptual noise substitution

For book 13, replace each spectral band with a deterministic vector of
unit energy multiplied by `2^(level/4)`. Initialize the level accumulator
to global gain minus 90. Subtract 256 from the first nine-bit value
before adding it. Later differences come from the scale codebook.

To make the PCM comparison reproducible, use the same sequence parameters
as the [FFmpeg reference](https://github.com/FFmpeg/FFmpeg/tree/n7.1.6/libavcodec/aac).
Start at `0x1f2e3d4c` per decoder. Before each line, multiply the state by
1,664,525 and add 1,013,904,223 modulo 2^32. Interpret the result as
signed. Consume the sequence in channel, group, band and window order.
For each window's band, accumulate the sum of squares in 128 bits,
take the integer square root and normalize with 28 fractional bits.
Other decoders may use different noise sequences. Correlated noise in
both channels of a mid/side band returns an unsupported error.

## Checks and numerical evidence

Rattle checks rotation bounds, transform lengths, accepted window
transitions, saturation at both PCM endpoints and the output count
per channel. Fixed-point intermediates checked by `bound` must fit
within ±2^59 inclusive. An excessive gain or transform stage returns
`Error::Unsupported`. Numerical agreement with other AAC decoders is
tested on examples. These contracts do not establish a global error
bound for the transform.

Run the [suite](toolchain.md) with fixtures enabled to reproduce the
[comparisons](../tests/synthesis/check.py). The offline cases pin
SHA-256 over each full FFmpeg PCM stream. Six sample positions across
those streams have one-count differences. The test stores the reference
values at those positions, checks the complete reference digest and
measures error against the original unmodified decoder output. With
fixtures enabled, it also compares all bytes as signed samples against
a live FFmpeg decode and generates three additional inputs.

| Signal | Samples across channels | Max error | SNR (dB) |
| --- | ---: | ---: | ---: |
| Mono with both window shapes and all sequences | 9,216 | 1 | 110.25 |
| Noise substitution across window changes | 9,216 | 1 | 101.22 |
| Stereo silence | 18,432 | 0 | Exact |
| Left only | 18,432 | 1 | 110.25 |
| Intensity sign and scale | 12,288 | 0 | Exact |
| Mid/side | 8,192 | 0 | Exact |
| Positive and negative saturation | 4,096 | 1 | 120.90 |
| Generated mono impulses, 48 kHz | 17,408 | 0 | Exact |
| Generated separate stereo tones, 44.1 kHz | 34,816 | 1 | 107.84 |
| Generated right only, 32 kHz | 34,816 | 1 | 110.08 |

SNR uses ten times the base-10 logarithm of total reference energy
divided by total squared error. The live runs used the same pinned
FFmpeg version as the offline measurements. Other encoder versions can
change the input coefficients. Tests also cover all 16 ordered pairs
of window sequences and reject a mid/side sum exceeding the guard range.
