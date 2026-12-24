# AVC metadata

For an `AVC1` [sample description](sample.md), call
[`avc::read`](../src/avc.rt) with the walker and `description.config`.
A successful `Video` contains the visible width and height in pixels, the raw
`level_idc` and a profile. Use `profile.name()` for the exact JSON spelling.

The reader follows the AVCDecoderConfigurationRecord in ISO/IEC 14496-15 and
the parameter set syntax in [ITU-T H.264](https://www.itu.int/rec/T-REC-H.264)
sections 7.3.2 and 7.4.2. It reads parameter sets directly from metadata, so
it needs no frame data, sample index or decoder.

## Accepted records

- Version 1 with a one-, two- or four-byte NAL length field for samples.
  Inside the record itself, every parameter set length occupies two bytes.
- One SPS and at least one PPS. Each PPS must reference that SPS. The record's
  profile, constraint flags and level must agree with the SPS.
- Baseline, Constrained Baseline, Main and High with 8-bit 4:2:0 samples.
  For Baseline, `constraint_set1_flag` identifies Constrained Baseline.
  High records can end after the PPS list or include the 4:2:0, 8-bit
  extension fields with no SPS extension units.

`Malformed` covers missing or truncated parameter sets, invalid NAL headers,
bad escapes, inconsistent identifiers or header fields, invalid trailing bits
and crops that leave no visible picture. `Unsupported` covers other profiles,
bit depths, chroma formats, multiple SPSs, unsupported High extension fields and
dimensions too large for `u32`. A failed file operation yields `Io`.

The reader bounds each fetch to the supplied configuration. The largest unit
is 65,535 bytes, even in a multi-gigabyte `avcC` box. It processes one PPS at
a time and allocates no buffers based on reported frame dimensions.

## Crop arithmetic and proof coverage

For an SPS reporting ten macroblocks across and six map units down in a
progressive sequence, the coded size is 160 × 96. A bottom offset of three
removes six rows, leaving 160 × 90.

The contract on `dimension` proves the following equation for accepted results.
Here `last` is the corresponding minus-one field from the SPS. Use `F = 2`
only for the vertical dimension when `frame_mbs_only_flag` is clear. Otherwise
use `F = 1`.

```text
visible + 2 × F × (before + after) = 16 × F × (last + 1)
1 ≤ visible ≤ 4,294,967,295
```

`read` proves both reported dimensions are positive and representable.
`take` proves that a successful fetch advances the relative cursor by exactly
the requested length and stays inside the configuration. These guarantees
assume a stable file. The bitstream syntax, profile selection, emulation
prevention, scaling lists, VUI and PPS handling are covered by tests. The
reader consumes these fields to check framing. It does not establish decoder
conformance, validate every coding constraint or apply display scaling or rotation.

## Checks

Run `bash scripts/verify-smoke.sh` for the proofs and synthetic tests.
For a direct comparison with ffprobe, install the [fixture tools](../fixtures/README.md),
generate the fixtures and run the suite with their directory.

```sh
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

The optional step compares profile, level, width and height on five video-bearing
fixtures. It also creates three temporary black clips with FFmpeg, covering
cropped and uncropped frames, and compares those in the same way.
