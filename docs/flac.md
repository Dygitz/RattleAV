# Decode native FLAC to PCM16 WAV

[Build the command](toolchain.md), then choose a new destination name.

```sh
build/rattleav -i input.flac -c pcm_s16le output.wav
```

The [decoder](../src/flac.rt) accepts a subset of [native FLAC](https://www.rfc-editor.org/rfc/rfc9639.html).
It produces signed 16-bit little-endian samples in their original channel order
and at the original rate. No resampling or volume change occurs. A file that
uses an unsupported mode anywhere fails the conversion.

`flac::decode` takes a complete borrowed byte slice and returns an owned
`Audio` containing the rate, [PCM layout](layout.md) and interleaved sample
bytes. `flac::to_wav` passes those bytes to the [WAV writer](wav.md).
The WAV contains only the PCM format and sample data. FLAC metadata is omitted.

## Try a known input

Use FFmpeg to create a short silent file with independent channels. Run the conversion with unused file names. FFmpeg is only needed to generate the example.

```sh
ffmpeg -nostdin -n -v error -f lavfi -i anullsrc=r=48000:cl=stereo -t 1 -c:a flac -ch_mode indep silence.flac
build/rattleav -i silence.flac -c pcm_s16le silence.wav
```

The WAV should contain 48,000 stereo frames, or 192,000 bytes of PCM.
As with [MP4 copying](copy.md#publication-and-interruption), use a stable
regular input file and a new output path on a Linux filesystem that can
link anonymous files. The command finishes decoding before staging the
output. Status 0 means success, 2 indicates usage, 3 indicates I/O failure,
4 covers malformed or truncated input and checksum errors, and 5 covers
unsupported features and resource limits.

## Accepted stream

- Require `fLaC` followed by one 34-byte STREAMINFO block. Walk metadata
  blocks by their declared lengths through the last-block flag. Reject a
  repeated STREAMINFO or type 127. Skip all other metadata without parsing
  its contents.
- Accept 16 bits per sample, one or two independent channels, a rate of
  1–655,350 Hz and a known, positive total sample count per channel. Limit
  the input to 64 MiB and the count to 16,777,216 per channel.
- Require equal minimum and maximum block sizes of 16–65,535. Each frame
  uses the fixed-block strategy with consecutive frame numbers starting
  at zero and shortest-form encodings. Only the final block may be smaller,
  even a single sample. Reject data after the declared total.
- Accept block size codes 1–15 and sample rate codes 0–14, including explicit
  fields. Require the frame rate to agree with STREAMINFO. The depth must be
  inherited or explicitly 16 bits. The independent channel assignment must
  match the channel count.
- Each channel has one constant or verbatim subframe. Both can occur within
  one stereo frame. Reject wasted bits, stereo decorrelation, fixed prediction
  and linear prediction. Many encoders use prediction by default.

## Frame checks and storage

Check the CRC-8 of each header and the CRC-16 of each frame before appending
its samples. Check each complete frame length, including the two CRC bytes at
the end, against both STREAMINFO frame byte bounds when nonzero. The decoder
does not recompute the optional STREAMINFO MD5 digest. Frame checksums do
not authenticate the file.

Subframes borrow the encoded input. A constant channel provides one sample
for the entire block. A verbatim channel provides two bytes per sample. For
a stereo block with 256 samples per channel, a constant left and verbatim
right channel occupy 2 and 512 bytes respectively, excluding subframe headers.
The interleaved output contains 1,024 bytes.

The decoder reserves at most 64 MiB of PCM. The input, PCM and a separate
WAV buffer with its 44-byte header may coexist. These are limits on logical
lengths. Actual allocation sizes and available memory depend on the host.

## What the verifier checks

The count in STREAMINFO is per channel. The parser contract extracts it
as the low 36 bits of the eight bytes at file offset 18. On successful
decoding, `Audio.pcm.frames` equals this field and the PCM byte length equals
that count times twice the number of channels.

Two [loop invariants](../copy/proofs/Invariants.antt) connect those quantities.

1. After interleaving the first `i` samples of each channel, the output
   has grown by exactly `2 × i` bytes for mono or `4 × i` bytes for stereo.
   A successful frame consumes its accepted block count without exceeding
   the remaining stream count.
2. After `done` samples per channel across frames, `done` is bounded by
   the declared total and the output length is `2 × done` or `4 × done`.
   The frame loop exits on success only when `done` reaches that total.
   The [layout constructor](../src/layout.rt) then recovers the same count.

The count proof does not establish individual sample values, interpretation
of every frame code, CRC correctness or file I/O. The [conversion tests](../tests/test_flac.py)
compare sample bytes and channel order with known inputs and, with fixtures
enabled, FFmpeg. They include mixed subframes, explicit rates, a short final
frame, frame numbers crossing 127, truncation, invalid checksums and
unsupported predictive streams. Follow the [toolchain guide](toolchain.md)
and run from the repository root.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```
