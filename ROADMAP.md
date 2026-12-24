# RattleAV roadmap

The first useful result is a command that can tell you which tracks a local MP4 contains, their durations and the visible video dimensions without decoding frames. Later work builds on the same readers and timestamp model.

[Milestones](https://github.com/Dygitz/RattleAV/milestones) track progress. The issue links below lead to the acceptance criteria. Release numbers indicate intended order, with no fixed dates.

## Where to start

Three tasks can begin in parallel.

- **Interface** — [#1](https://github.com/Dygitz/RattleAV/issues/1) defines what callers can rely on. Once the fields are agreed, [#4](https://github.com/Dygitz/RattleAV/issues/4) is a small first contribution.
- **Implementation** — [#2](https://github.com/Dygitz/RattleAV/issues/2) gets one proof running in CI. Then [#5](https://github.com/Dygitz/RattleAV/issues/5) and [#6](https://github.com/Dygitz/RattleAV/issues/6) build the reader that everything else uses.
- **Reuse** — [#3](https://github.com/Dygitz/RattleAV/issues/3) checks dependencies and licensing before any outside implementation or proofs are incorporated.

For the first end-to-end demo, inspect an MP4 with one H.264 and one AAC track. Compare the declared JSON fields with ffprobe and show that moving the movie header to the end of the file leaves those fields unchanged.

## [v0.1 · Inspect MP4 files](https://github.com/Dygitz/RattleAV/milestone/1)

Ship rattleprobe for local, unencrypted MP4 files. Compare a documented set of JSON fields with ffprobe, check parser contracts, and publish reproducible benchmarks.

| Issue | Work | Depends on |
| --- | --- | --- |
| [#1](https://github.com/Dygitz/RattleAV/issues/1) | Define the rattleprobe v0.1 compatibility contract | Ready |
| [#2](https://github.com/Dygitz/RattleAV/issues/2) | Pin a Rattle toolchain and run a proof in CI | Ready |
| [#3](https://github.com/Dygitz/RattleAV/issues/3) | Audit reuse options for rattle2 and upstream Rust libraries | Ready |
| [#4](https://github.com/Dygitz/RattleAV/issues/4) | Generate a small, reproducible MP4 fixture set | [#1](https://github.com/Dygitz/RattleAV/issues/1) |
| [#5](https://github.com/Dygitz/RattleAV/issues/5) | Prove bounds and progress for a byte reader | [#2](https://github.com/Dygitz/RattleAV/issues/2) |
| [#6](https://github.com/Dygitz/RattleAV/issues/6) | Walk MP4 boxes without loading media payloads | [#5](https://github.com/Dygitz/RattleAV/issues/5) |
| [#7](https://github.com/Dygitz/RattleAV/issues/7) | Read movie metadata and enumerate every track | [#1](https://github.com/Dygitz/RattleAV/issues/1), [#6](https://github.com/Dygitz/RattleAV/issues/6) |
| [#8](https://github.com/Dygitz/RattleAV/issues/8) | Parse sample descriptions and identify supported codecs | [#7](https://github.com/Dygitz/RattleAV/issues/7) |
| [#9](https://github.com/Dygitz/RattleAV/issues/9) | Extract H.264 profile, level and displayed dimensions | [#8](https://github.com/Dygitz/RattleAV/issues/8) |
| [#10](https://github.com/Dygitz/RattleAV/issues/10) | Report AAC sample rate and channel count | [#8](https://github.com/Dygitz/RattleAV/issues/8) |
| [#11](https://github.com/Dygitz/RattleAV/issues/11) | Compute durations and time bases with exact arithmetic | [#7](https://github.com/Dygitz/RattleAV/issues/7) |
| [#12](https://github.com/Dygitz/RattleAV/issues/12) | Expose the rattleprobe CLI and deterministic JSON output | [#1](https://github.com/Dygitz/RattleAV/issues/1), [#9](https://github.com/Dygitz/RattleAV/issues/9), [#10](https://github.com/Dygitz/RattleAV/issues/10), [#11](https://github.com/Dygitz/RattleAV/issues/11) |
| [#13](https://github.com/Dygitz/RattleAV/issues/13) | Compare rattleprobe output with ffprobe in CI | [#4](https://github.com/Dygitz/RattleAV/issues/4), [#12](https://github.com/Dygitz/RattleAV/issues/12) |
| [#14](https://github.com/Dygitz/RattleAV/issues/14) | Document proof coverage and exercise parser failure paths | [#5](https://github.com/Dygitz/RattleAV/issues/5), [#6](https://github.com/Dygitz/RattleAV/issues/6), [#7](https://github.com/Dygitz/RattleAV/issues/7), [#8](https://github.com/Dygitz/RattleAV/issues/8), [#9](https://github.com/Dygitz/RattleAV/issues/9), [#10](https://github.com/Dygitz/RattleAV/issues/10), [#11](https://github.com/Dygitz/RattleAV/issues/11) |
| [#15](https://github.com/Dygitz/RattleAV/issues/15) | Benchmark MP4 inspection against ffprobe | [#13](https://github.com/Dygitz/RattleAV/issues/13) |
| [#16](https://github.com/Dygitz/RattleAV/issues/16) | Prepare the v0.1 rattleprobe preview | [#3](https://github.com/Dygitz/RattleAV/issues/3), [#13](https://github.com/Dygitz/RattleAV/issues/13), [#14](https://github.com/Dygitz/RattleAV/issues/14), [#15](https://github.com/Dygitz/RattleAV/issues/15) |

A reviewer can reproduce the preview from a clean checkout, compare its JSON against ffprobe and trace each proof claim to a checked contract.

## [v0.2 · Remux MP4 without re-encoding](https://github.com/Dygitz/RattleAV/milestone/2)

Map samples to byte ranges and timestamps, copy supported tracks into a new MP4, and check that payloads, ordering and timing survive the round trip.

| Issue | Work | Depends on |
| --- | --- | --- |
| [#17](https://github.com/Dygitz/RattleAV/issues/17) | Index ordinary MP4 samples by file offset and size | [#7](https://github.com/Dygitz/RattleAV/issues/7), [#8](https://github.com/Dygitz/RattleAV/issues/8) |
| [#18](https://github.com/Dygitz/RattleAV/issues/18) | Recover sample timing and sync flags | [#11](https://github.com/Dygitz/RattleAV/issues/11), [#17](https://github.com/Dygitz/RattleAV/issues/17) |
| [#19](https://github.com/Dygitz/RattleAV/issues/19) | Write a deterministic MP4 from indexed tracks | [#17](https://github.com/Dygitz/RattleAV/issues/17), [#18](https://github.com/Dygitz/RattleAV/issues/18) |
| [#20](https://github.com/Dygitz/RattleAV/issues/20) | Implement rattleav stream copy for supported MP4 files | [#19](https://github.com/Dygitz/RattleAV/issues/19) |
| [#21](https://github.com/Dygitz/RattleAV/issues/21) | Verify sample preservation across an MP4 round trip | [#20](https://github.com/Dygitz/RattleAV/issues/20) |

A second reader can recover the same compressed samples, in the same order, with equivalent presentation times after stream copy.

## [v0.3 · Decode and transform media](https://github.com/Dygitz/RattleAV/milestone/3)

Build the first audio and image pipelines with PCM, lossless formats and a reference pixel scaler. Compare optimized implementations with simple reference functions.

| Issue | Work | Depends on |
| --- | --- | --- |
| [#22](https://github.com/Dygitz/RattleAV/issues/22) | Define audio buffers and image planes with checked layouts | [#5](https://github.com/Dygitz/RattleAV/issues/5) |
| [#23](https://github.com/Dygitz/RattleAV/issues/23) | Read and write 16-bit PCM WAV files | [#22](https://github.com/Dygitz/RattleAV/issues/22) |
| [#24](https://github.com/Dygitz/RattleAV/issues/24) | Decode an explicit subset of lossless PNG images | [#22](https://github.com/Dygitz/RattleAV/issues/22) |
| [#25](https://github.com/Dygitz/RattleAV/issues/25) | Build a reference scaler and compare a vectorized implementation | [#22](https://github.com/Dygitz/RattleAV/issues/22) |
| [#26](https://github.com/Dygitz/RattleAV/issues/26) | Decode a lossless FLAC subset to PCM | [#23](https://github.com/Dygitz/RattleAV/issues/23) |

Reference outputs match for the supported lossless formats. The scaler documents its rounding rule and shows where the optimized path matches the reference.

## [Future · Video codecs and streaming](https://github.com/Dygitz/RattleAV/milestone/4)

Explore H.264 decoding, fragmented MP4, WebM, streaming and encoding. Each experiment should define a supported subset and publish its limits before broader adoption.

| Issue | Work | Depends on |
| --- | --- | --- |
| [#27](https://github.com/Dygitz/RattleAV/issues/27) | Read fragmented MP4 across initialization and media segments | [#3](https://github.com/Dygitz/RattleAV/issues/3), [#17](https://github.com/Dygitz/RattleAV/issues/17), [#18](https://github.com/Dygitz/RattleAV/issues/18) |
| [#28](https://github.com/Dygitz/RattleAV/issues/28) | Prototype WebM inspection with a bounded EBML reader | [#5](https://github.com/Dygitz/RattleAV/issues/5), [#12](https://github.com/Dygitz/RattleAV/issues/12) |
| [#29](https://github.com/Dygitz/RattleAV/issues/29) | Decode one H.264 intra frame against a reference | [#9](https://github.com/Dygitz/RattleAV/issues/9), [#22](https://github.com/Dygitz/RattleAV/issues/22) |
| [#30](https://github.com/Dygitz/RattleAV/issues/30) | Package fragmented MP4 as a local HLS presentation | [#27](https://github.com/Dygitz/RattleAV/issues/27) |
| [#31](https://github.com/Dygitz/RattleAV/issues/31) | Evaluate a first encoder and measure rate, quality and speed | [#25](https://github.com/Dygitz/RattleAV/issues/25), [#29](https://github.com/Dygitz/RattleAV/issues/29) |

These are independent experiments. Promote a feature to a release only after defining its supported inputs, evidence of correctness and remaining limitations.

## Reporting results

For every supported operation, link the specification and list the assumptions, tested inputs and unsupported cases. A proof that a sample fits in the file does not establish that its timestamp is correct. Record these as separate claims.

Use the [ffprobe documentation](https://ffmpeg.org/ffprobe.html) for command behavior and independent readers for interoperability. Include thread counts, build flags, cache conditions and matching output checks when reporting timings. For lossy encoders, compare speed at comparable quality and bitrate.
