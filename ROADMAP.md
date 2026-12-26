# RattleAV roadmap

The v1.0 goal is a checked MP4-to-MP4 transcode on a documented subset of
H.264 and AAC. A user should be able to select a video, resize it and write
a new MP4 with synchronized audio, using RattleAV alone. Each release below
has an observable result. [GitHub milestones](https://github.com/Dygitz/RattleAV/milestones)
track completion. These are targets without fixed dates.

## Available today

Build the [two commands](README.md#try-it) on x86-64 Linux. Inspect MP4
or [WebM](docs/webm.md) metadata, [select and copy MP4 tracks](docs/copy.md),
[trim](docs/trim.md) or [join](docs/join.md) compatible video clips,
[package fragmented H.264 and AAC as HLS](docs/hls.md),
[decode Baseline H.264 to YUV420 with frame timings](docs/decode.md),
[extract supported AAC-LC audio to WAV](docs/extract.md),
[extract both tracks on a shared timeline](docs/sync.md) or
[convert supported FLAC](docs/flac.md).
The [intra decoder](docs/intra.md) and [encoder](docs/encoder.md) handle
individual pictures. The [timed encoder](docs/timed.md) builds on
[quantized IDRs](docs/residual.md) to encode frames up to 128 × 128 as
Annex B sequences with P pictures and separate timestamps. The
[rate controller](docs/rate.md) supports bounded output with published
quality, speed and memory measurements.
The [raw video command](docs/filters.md) can crop,
resize and convert decoded frames to RGB24 with explicit color metadata.
The [color library](docs/color.md) also supports the reverse conversion.
See the [proof map](docs/proof-coverage.md) for the
boundary between verified properties and reference tests.

## Release plan

| Target | Result | Issues |
| --- | --- | --- |
| [v0.4 · Edit MP4 and package synchronized HLS](https://github.com/Dygitz/RattleAV/milestone/5) | Select tracks, trim on keyframes, join compatible MP4 clips and package synchronized H.264 and AAC as local HLS. Check packet identity and clocks at every boundary. | 4 |
| [v0.5 · Decode H.264 Baseline video](https://github.com/Dygitz/RattleAV/milestone/6) | Decode a documented progressive 8-bit 4:2:0 Baseline subset from MP4. Compare complete I and P frame sequences with an independent decoder. | 5 |
| [v0.6 · Decode AAC and synchronize playback](https://github.com/Dygitz/RattleAV/milestone/7) | Decode mono and stereo AAC-LC to PCM. Align audio and video on a shared timeline with explicit priming, padding and drift checks. | 4 |
| [v0.7 · Crop, resize and convert video frames](https://github.com/Dygitz/RattleAV/milestone/8) | Process decoded frames with checked layouts, chroma alignment, deterministic scaling and explicit color conversion. Compare optimized paths with scalar references. | 4 |
| [v0.8 · Encode continuous H.264 video](https://github.com/Dygitz/RattleAV/milestone/9) | Extend the intra encoder to timed sequences with motion prediction, rate control and decoder agreement. Publish reproducible quality, speed and memory measurements. | 4 |
| [v0.9 · Transcode MP4 end to end](https://github.com/Dygitz/RattleAV/milestone/10) | Connect demuxing, decoding, filtering, H.264 encoding and MP4 writing. Preserve compatible AAC or encode supported PCM to AAC-LC and validate synchronized output. | 4 |
| [v1.0 · Verify, harden and distribute RattleAV](https://github.com/Dygitz/RattleAV/milestone/11) | Ship a reproducible release of the supported MP4 pipeline. Document proof boundaries, interoperability, performance, platform support and failure behavior. | 4 |

The tables below list direct dependencies. Independent rows can proceed in
parallel. For each change, include a reproducible positive case, a rejection
case and a statement of what the contracts establish. Compare with an
independent implementation wherever the output has a standard representation.
Decoder comparisons cover the tested inputs. Track proof obligations for
other inputs separately.

## [v0.4 · Edit MP4 and package synchronized HLS](https://github.com/Dygitz/RattleAV/milestone/5)

| Issue | Work | Depends on |
| --- | --- | --- |
| [#63](https://github.com/Dygitz/RattleAV/issues/63) | Select MP4 tracks by stream index during stream copy | [#20](https://github.com/Dygitz/RattleAV/issues/20), [#21](https://github.com/Dygitz/RattleAV/issues/21) |
| [#64](https://github.com/Dygitz/RattleAV/issues/64) | Package synchronized H.264 and AAC-LC fragments as local HLS | [#27](https://github.com/Dygitz/RattleAV/issues/27), [#30](https://github.com/Dygitz/RattleAV/issues/30) |
| [#65](https://github.com/Dygitz/RattleAV/issues/65) | Trim an AVC MP4 at exact keyframe boundaries without re-encoding | [#18](https://github.com/Dygitz/RattleAV/issues/18), [#19](https://github.com/Dygitz/RattleAV/issues/19), [#20](https://github.com/Dygitz/RattleAV/issues/20) |
| [#66](https://github.com/Dygitz/RattleAV/issues/66) | Concatenate two compatible AVC MP4 clips without re-encoding | [#65](https://github.com/Dygitz/RattleAV/issues/65) |

## [v0.5 · Decode H.264 Baseline video](https://github.com/Dygitz/RattleAV/milestone/6)

| Issue | Work | Depends on |
| --- | --- | --- |
| [#67](https://github.com/Dygitz/RattleAV/issues/67) | Read AVC access units from MP4 and define the Baseline subset | [#18](https://github.com/Dygitz/RattleAV/issues/18), [#29](https://github.com/Dygitz/RattleAV/issues/29) |
| [#68](https://github.com/Dygitz/RattleAV/issues/68) | Decode CAVLC residuals and inverse transforms for 4:2:0 | [#29](https://github.com/Dygitz/RattleAV/issues/29) |
| [#69](https://github.com/Dygitz/RattleAV/issues/69) | Reconstruct complete progressive intra pictures | [#67](https://github.com/Dygitz/RattleAV/issues/67), [#68](https://github.com/Dygitz/RattleAV/issues/68) |
| [#70](https://github.com/Dygitz/RattleAV/issues/70) | Decode predictive pictures and manage reference frames | [#69](https://github.com/Dygitz/RattleAV/issues/69) |
| [#71](https://github.com/Dygitz/RattleAV/issues/71) | Expose MP4 to raw YUV decoding and publish a compatibility matrix | [#70](https://github.com/Dygitz/RattleAV/issues/70), [#63](https://github.com/Dygitz/RattleAV/issues/63) |

## [v0.6 · Decode AAC and synchronize playback](https://github.com/Dygitz/RattleAV/milestone/7)

| Issue | Work | Depends on |
| --- | --- | --- |
| [#72](https://github.com/Dygitz/RattleAV/issues/72) | Read bounded AAC-LC access units and spectral coefficients | [#10](https://github.com/Dygitz/RattleAV/issues/10), [#18](https://github.com/Dygitz/RattleAV/issues/18) |
| [#73](https://github.com/Dygitz/RattleAV/issues/73) | Reconstruct AAC-LC samples and overlap successive windows | [#72](https://github.com/Dygitz/RattleAV/issues/72), [#22](https://github.com/Dygitz/RattleAV/issues/22) |
| [#74](https://github.com/Dygitz/RattleAV/issues/74) | Extract AAC tracks to gapless PCM WAV | [#73](https://github.com/Dygitz/RattleAV/issues/73), [#63](https://github.com/Dygitz/RattleAV/issues/63), [#23](https://github.com/Dygitz/RattleAV/issues/23) |
| [#75](https://github.com/Dygitz/RattleAV/issues/75) | Synchronize decoded audio and video on a shared timeline | [#71](https://github.com/Dygitz/RattleAV/issues/71), [#74](https://github.com/Dygitz/RattleAV/issues/74), [#64](https://github.com/Dygitz/RattleAV/issues/64) |

## [v0.7 · Crop, resize and convert video frames](https://github.com/Dygitz/RattleAV/milestone/8)

| Issue | Work | Depends on |
| --- | --- | --- |
| [#76](https://github.com/Dygitz/RattleAV/issues/76) | Crop planar YUV frames with verified chroma alignment | [#22](https://github.com/Dygitz/RattleAV/issues/22), [#67](https://github.com/Dygitz/RattleAV/issues/67) |
| [#77](https://github.com/Dygitz/RattleAV/issues/77) | Scale all three YUV planes to arbitrary supported sizes | [#25](https://github.com/Dygitz/RattleAV/issues/25), [#76](https://github.com/Dygitz/RattleAV/issues/76) |
| [#78](https://github.com/Dygitz/RattleAV/issues/78) | Convert between YUV420 and RGB with explicit color metadata | [#22](https://github.com/Dygitz/RattleAV/issues/22) |
| [#79](https://github.com/Dygitz/RattleAV/issues/79) | Connect crop, scale and color conversion to the decode path | [#76](https://github.com/Dygitz/RattleAV/issues/76), [#77](https://github.com/Dygitz/RattleAV/issues/77), [#78](https://github.com/Dygitz/RattleAV/issues/78), [#71](https://github.com/Dygitz/RattleAV/issues/71) |

## [v0.8 · Encode continuous H.264 video](https://github.com/Dygitz/RattleAV/milestone/9)

| Issue | Work | Depends on |
| --- | --- | --- |
| [#80](https://github.com/Dygitz/RattleAV/issues/80) | Evaluate directional intra prediction and prove reconstructed edge agreement | [#31](https://github.com/Dygitz/RattleAV/issues/31), [#29](https://github.com/Dygitz/RattleAV/issues/29) |
| [#81](https://github.com/Dygitz/RattleAV/issues/81) | Encode quantized residuals with a verified transform and CAVLC | [#80](https://github.com/Dygitz/RattleAV/issues/80), [#68](https://github.com/Dygitz/RattleAV/issues/68) |
| [#82](https://github.com/Dygitz/RattleAV/issues/82) | Encode timed IDR and P pictures with bounded motion search | [#81](https://github.com/Dygitz/RattleAV/issues/81), [#70](https://github.com/Dygitz/RattleAV/issues/70) |
| [#83](https://github.com/Dygitz/RattleAV/issues/83) | Control encoder bitrate and validate continuous H.264 output | [#82](https://github.com/Dygitz/RattleAV/issues/82) |

## [v0.9 · Transcode MP4 end to end](https://github.com/Dygitz/RattleAV/milestone/10)

| Issue | Work | Depends on |
| --- | --- | --- |
| [#84](https://github.com/Dygitz/RattleAV/issues/84) | Encode a supported mono and stereo AAC-LC subset | [#73](https://github.com/Dygitz/RattleAV/issues/73), [#74](https://github.com/Dygitz/RattleAV/issues/74) |
| [#85](https://github.com/Dygitz/RattleAV/issues/85) | Mux newly encoded H.264 and timed AAC packets into MP4 | [#19](https://github.com/Dygitz/RattleAV/issues/19), [#83](https://github.com/Dygitz/RattleAV/issues/83), [#75](https://github.com/Dygitz/RattleAV/issues/75) |
| [#86](https://github.com/Dygitz/RattleAV/issues/86) | Connect the MP4 transcoding pipeline in rattleav | [#85](https://github.com/Dygitz/RattleAV/issues/85), [#79](https://github.com/Dygitz/RattleAV/issues/79), [#84](https://github.com/Dygitz/RattleAV/issues/84) |
| [#87](https://github.com/Dygitz/RattleAV/issues/87) | Verify transcoded output against independent readers and decoders | [#86](https://github.com/Dygitz/RattleAV/issues/86) |

## [v1.0 · Verify, harden and distribute RattleAV](https://github.com/Dygitz/RattleAV/milestone/11)

| Issue | Work | Depends on |
| --- | --- | --- |
| [#88](https://github.com/Dygitz/RattleAV/issues/88) | Audit and compose the supported transcoder’s correctness claims | [#87](https://github.com/Dygitz/RattleAV/issues/87) |
| [#89](https://github.com/Dygitz/RattleAV/issues/89) | Harden malformed-input handling and bound resource use | [#86](https://github.com/Dygitz/RattleAV/issues/86) |
| [#90](https://github.com/Dygitz/RattleAV/issues/90) | Prepare reproducible builds, distribution and platform checks | [#86](https://github.com/Dygitz/RattleAV/issues/86), [#16](https://github.com/Dygitz/RattleAV/issues/16) |
| [#91](https://github.com/Dygitz/RattleAV/issues/91) | Qualify the v1.0 MP4 pipeline and publish release evidence | [#88](https://github.com/Dygitz/RattleAV/issues/88), [#89](https://github.com/Dygitz/RattleAV/issues/89), [#90](https://github.com/Dygitz/RattleAV/issues/90) |

## Completed foundations

| Milestone | Delivered | Issues |
| --- | --- | --- |
| [v0.1](https://github.com/Dygitz/RattleAV/milestone/1) | [MP4 inspection and JSON compatibility](docs/preview.md), toolchain, fixtures and benchmarks | [#1](https://github.com/Dygitz/RattleAV/issues/1)–[#16](https://github.com/Dygitz/RattleAV/issues/16) |
| [v0.2](https://github.com/Dygitz/RattleAV/milestone/2) | MP4 sample indexing, timing, writing and [stream copy preservation](docs/roundtrip.md) | [#17](https://github.com/Dygitz/RattleAV/issues/17)–[#21](https://github.com/Dygitz/RattleAV/issues/21) |
| [v0.3](https://github.com/Dygitz/RattleAV/milestone/3) | [Layouts](docs/layout.md), WAV, PNG, FLAC and [2× scaling](docs/scale.md) | [#22](https://github.com/Dygitz/RattleAV/issues/22)–[#26](https://github.com/Dygitz/RattleAV/issues/26) |
| [Codec and streaming experiments](https://github.com/Dygitz/RattleAV/milestone/4) | [Fragmented MP4](docs/fragments.md), WebM, local HLS and [intra coding measurements](docs/encoder.md#measurements) | [#27](https://github.com/Dygitz/RattleAV/issues/27)–[#31](https://github.com/Dygitz/RattleAV/issues/31) |

## Reporting results

Record the toolchain revision, fixtures, commands, assumptions and known
limitations. State which calculations and compositions are machine-checked
and name any trusted interfaces. Check compressed sample identity for copy
operations. For lossy processing, compare quality, rate and speed on the
same inputs and report CPU, memory, thread count and cache conditions.
