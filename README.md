# RattleAV

**rattleprobe** reads MP4 track metadata and prints JSON. The parser and CLI are written in [Rattle](https://github.com/anthropics/rattle), with contracts in AnTT. The reader seeks past media payloads, so it can find the movie header at either end of a file without decoding frames.

## Build and run

Use x86-64 Linux with AVX2. The [toolchain guide](docs/toolchain.md) lists dependencies, disk space and offline build instructions. The first build downloads a pinned compiler and standard library.

```sh
bash scripts/build.sh
build/rattleprobe --help
build/rattleprobe -v error -show_format -show_streams -of json input.mp4
```

Select either section alone with `-show_streams` or `-show_format`. Use `--` for a filename beginning with a dash. The executable runs without FFmpeg, ffprobe or Python.

```sh
build/rattleprobe -show_streams input.mp4
build/rattleprobe -show_format -- -clip.mp4
```

The current [v0.1 subset](docs/rattleprobe-v0.1.md) covers unencrypted, non-fragmented local MP4 files containing [H.264](docs/avc.md) video or [AAC-LC](docs/aac.md) audio, including multiple tracks. Both selectors validate every track. Track IDs and stream order are preserved. Unknown durations are omitted. On an input error the command writes one diagnostic to stderr and returns a nonzero status.

## Verify the implementation

Run `bash scripts/verify-smoke.sh` to build the CLI, check the proofs and run the synthetic tests. The [proof map](docs/proof-coverage.md) distinguishes proved properties such as byte bounds and exact rounding from behavior checked with examples. The [fixture guide](fixtures/README.md) explains how to generate small files for comparison with ffprobe.

Library callers can use [`probe::read`](src/probe.rt) on an open file to obtain a typed report independently of [JSON formatting](src/json.rt). The report combines [track headers](docs/movie.md), [sample descriptions](docs/sample.md) and [presentation timing](docs/timing.md).

## Get involved

See the [roadmap](ROADMAP.md) and [first milestone](https://github.com/Dygitz/RattleAV/milestone/1). Reports of metadata discrepancies are most useful with a small reproducible input, the exact command and the expected fields.

## License

The project license is undecided. Please discuss licensing and provenance before submitting code or third-party material.
