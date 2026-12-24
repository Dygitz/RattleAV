# RattleAV

RattleAV is an experimental multimedia project in [Rattle](https://github.com/anthropics/rattle). Its first tool, **rattleprobe**, will inspect MP4 files and report track metadata as JSON. The longer-term goal is to support familiar FFmpeg workflows with machine-checked guarantees for specific operations.

**Status** — The library can walk MP4 boxes, read movie headers and enumerate tracks in file order. The command-line tool is still in development.

Run `bash scripts/verify-smoke.sh` on x86-64 Linux with AVX2 to check the proofs and run the tests. See the [build requirements](docs/toolchain.md), [movie reader](docs/movie.md) and [fixture guide](fixtures/README.md).

## First release

The first target is a local MP4 containing H.264 video, AAC audio, or both. A user should be able to inspect a file without decoding frames or loading the entire media payload.

Planned interface for v0.1

```sh
rattleprobe -v error -show_format -show_streams -of json input.mp4
```

The [compatibility contract](docs/rattleprobe-v0.1.md) defines the target ffprobe fields, options and error behavior. The [roadmap](ROADMAP.md) tracks the remaining work.

## What counts as verified?

A parser can stay in bounds and still return the wrong duration. Each release should distinguish properties checked by a proof, behavior compared against a reference, and assumptions about the compiler, operating system and input. A benchmark measures performance separately.

The byte reader and box walker already check bounds and cursor progress through Rattle contracts. For remuxing, the goal is to show that every supported track keeps its compressed samples in order with the same presentation times.

## Get involved

Start with the [first milestone](https://github.com/Dygitz/RattleAV/milestone/1) or pick a [good first issue](https://github.com/Dygitz/RattleAV/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22). Share your approach on the issue before starting a large change. Examples of metadata discrepancies and small, reproducible test cases are especially useful.

## License

The project license is undecided. Please discuss licensing and provenance before submitting code or third-party material.
