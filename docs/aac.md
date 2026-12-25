# Reading AAC-LC configuration

For each `sample::MP4A` description, pass its `config` span to
[`aac::read(&mut walker, description.config)`](../src/aac.rt). Success
identifies AAC-LC. Use `Audio.sample_rate` in Hz for the decimal
`sample_rate` string and `Audio.channels` for the integer channel count.
The source is the AudioSpecificConfig (ASC) inside `esds`. Container
defaults can differ from the coded audio, especially for mono.

For decoding compressed packets, the [spectral reader](spectral.md)
requires a smaller set of configurations and checks each audio element.

## Accepted records

- A version-zero `esds` with zero flags contains one ES descriptor (tag 3).
  Priority and the optional OCR stream ID are skipped. URL and dependent
  streams are unsupported.
- Its decoder configuration (tag 4) declares MPEG-4 audio (0x40) with
  stream flags 0x15. Accept a single decoder-specific descriptor (tag 5)
  and optionally an MP4 SL configuration (tag 6, predefined 2) after tag 4.
  Other descriptor extensions are outside the supported subset.
- Audio object type 2 denotes LC. Frequency indices 0–12 map to the AAC
  table (96,000 down to 7,350 Hz). Index 15 supplies a nonzero unsigned
  24-bit rate. Reserved indices 13 and 14 are malformed.
- Channel configuration 1 means mono and 2 means stereo. Both frame
  lengths are accepted. `Audio.frame_samples` gives 1,024 samples for
  a clear `frameLengthFlag` and 960 for a set flag. The [HLS packager](hls.md)
  accepts only 1,024. Program configuration elements, other layouts,
  core-coder dependencies, extension flags, HE-AAC and parametric stereo
  are unsupported. The only accepted suffix is FFmpeg's three-byte
  `56 e5 00` sync extension explicitly signaling that SBR is absent.

Map `Malformed` (including truncated descriptors and invalid frequencies)
to exit 4, `Unsupported` to exit 5, and `Io` to exit 3. The library returns
an error to the caller without printing diagnostics.

## Bounds and tests

Each descriptor has a one-byte tag and one to four base-128 length bytes.
The reader accepts leading zero groups. It limits each header window to its
parent and partitions the remaining range into a body and following bytes.
No allocation depends on an input length. The ASC buffer holds eight bytes.
The contracted increase in the walker’s completed-read counter is at most
36 bytes per call to `aac::read`, including optional descriptors.

Contracts check that every accepted descriptor body and remainder fit their
parent, that the parser advances, and that a successful result reports a
positive 24-bit rate and one or two channels. The frequency table, descriptor
tags and interpretation of individual bits are checked by tests.

Run `bash scripts/verify-smoke.sh` for the [synthetic checks](../tests/aac/check.py).
To compare with ffprobe, first [generate fixtures](../fixtures/README.md).
Run `RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh`.
This mode creates temporary 44.1 kHz mono
and 48 kHz stereo AAC-LC clips from digital silence and compares both clips
and all five supported fixtures containing audio. FFmpeg and ffprobe are
needed only for this comparison.
