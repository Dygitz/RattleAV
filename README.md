# RattleAV

RattleAV is an experimental multimedia project in [Rattle](https://github.com/anthropics/rattle). Its first tool, **rattleprobe**, will inspect MP4 files and report track metadata as JSON. The longer-term goal is to support familiar FFmpeg workflows with machine-checked guarantees for specific operations.

**Status** — Planning. There is no executable or verified release yet. Follow the [roadmap](ROADMAP.md) or browse [open issues](https://github.com/Dygitz/RattleAV/issues).

## First release

The first target is a local MP4 containing H.264 video, AAC audio, or both. A user should be able to inspect a file without decoding frames or loading the entire media payload.

Planned interface for v0.1

```sh
rattleprobe -v error -show_format -show_streams -of json input.mp4
```

The [compatibility contract](https://github.com/Dygitz/RattleAV/issues/1) will define exactly which ffprobe fields and options are supported. FFmpeg will serve as a reference for comparison tests.

## What counts as verified?

A parser can stay in bounds and still return the wrong duration. Each release should distinguish properties checked by a proof, behavior compared against a reference, and assumptions about the compiler, operating system and input. A benchmark measures performance separately.

We plan to start with byte ranges, cursor progress and timestamp arithmetic. For remuxing, the goal is to show that every supported track keeps its compressed samples in order with the same presentation times.

## Get involved

Start with the [first milestone](https://github.com/Dygitz/RattleAV/milestone/1) or pick a [good first issue](https://github.com/Dygitz/RattleAV/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22). Share your approach on the issue before starting a large change. Examples of metadata discrepancies and small, reproducible test cases are especially useful.

## License

The project license is undecided. Please discuss licensing and provenance before submitting code or third-party material.
