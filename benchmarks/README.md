# MP4 inspection benchmark

For H.264 decoding, see [throughput and peak memory](../docs/decode.md#measurements)
and the [raw trials](decode.csv). For decoding with cropping, scaling and RGB
conversion, see the [filter measurements](../docs/filters.md#measurements)
and [per-trial results](filters.csv).

A fresh rattleprobe process reported two streams and movie metadata in a median **0.52–0.56 ms** across these four warm inputs. The installed ffprobe took **76.56–85.03 ms**. Its version command alone took 75.09 ms. These measurements are useful for scripts that launch one process per file. They tell us little about how fast the parsers would be inside a long-running program.

## Measurements

The table reports wall time in milliseconds, peak resident memory in KiB and logical input bytes read. Each row covers 50 new processes. See the [500 individual samples](results.csv).

| Input | Tool | Median ms | p95 ms | Max RSS KiB | Input bytes read |
| --- | --- | ---: | ---: | ---: | ---: |
| Startup control | rattleprobe | 0.387 | 0.693 | 152 | — |
| Startup control | ffprobe | 75.085 | 113.173 | 31,232 | — |
| 3,431 B · front | rattleprobe | 0.521 | 1.163 | 152 | 1,175 |
| 3,431 B · front | ffprobe | 77.509 | 115.559 | 35,980 | 3,431 |
| 3,431 B · end | rattleprobe | 0.535 | 1.231 | 152 | 1,175 |
| 3,431 B · end | ffprobe | 76.556 | 191.834 | 35,892 | 3,431 |
| 127,630,852 B · front | rattleprobe | 0.564 | 1.311 | 152 | 1,184 |
| 127,630,852 B · front | ffprobe | 85.025 | 362.090 | 36,608 | 65,536 |
| 127,630,852 B · end | rattleprobe | 0.558 | 1.528 | 152 | 1,184 |
| 127,630,852 B · end | ffprobe | 84.862 | 126.385 | 36,608 | 84,928 |

The large end-layout file had rattleprobe’s worst p95, 1.528 ms compared with 1.231 ms on the small end-layout file. Both large files required nine more bytes than the small files. Moving the large movie header to the end increased ffprobe reads by 19,392 bytes, yet its median barely changed. The large front-layout ffprobe p95 shows substantial variation. This is a single run on a shared virtual machine. Small differences between layouts could be noise.

## Reproduce

Use [the Linux build prerequisites](../docs/toolchain.md), a C compiler and [the pinned FFmpeg package](../fixtures/README.md#reference-build). Run from the repository root. Allow an extra 260 MB for generated media. The two builds accept the same offline `RATTLE_ARCHIVE`.

```sh
bash scripts/verify-smoke.sh
python3 -B fixtures/generate.py
python3 -B fixtures/compare.py build/rattleprobe
bash benchmarks/build.sh
bash benchmarks/media.sh
python3 -B benchmarks/run.py > build/measurements.csv
```

The last command prints the input hashes, read counts and summary to stderr. Only the raw samples go to stdout. Recompute the published summary without running either probe with `python3 -B benchmarks/run.py benchmarks/results.csv`.

## What was measured

- Both commands request the [v0.1 fields](../docs/rattleprobe-v0.1.md#json-on-success) for the same basename. The [driver](run.py) uses the shared ffprobe `-show_entries` list and both rattleprobe selectors. Every timed JSON result is checked against an untimed ffprobe run, including types, order and timing. The comparison happens outside the timer. A failed command or mismatch aborts the run.
- Each file contains H.264 High video and stereo AAC-LC at 48 kHz. The [small pairs](../fixtures/generate.py) last one second at 160×90. The [large pairs](media.sh) last 32 seconds at 640×360 with 32 Mbit/s constant-rate encoding and filler. Both layouts have one media payload. The driver checks size class and `moov` position. These files exercise seeking over a large payload with a small track count.
- Each file was read sequentially for hashing before timing. Three warm-up rounds preceded the 50 measured rounds. Caches stayed enabled. Input order rotates and the first tool alternates each round. No CPU pinning or cache flushes were used.
- The [launcher](measure.c) measures monotonic time from before fork through process exit, including loading, parsing, JSON output to a pipe and shutdown. The no-file controls run `rattleprobe --help` and `ffprobe -version`. Subtracting their medians gives roughly 0.13–0.18 ms and 1.47–9.94 ms respectively. These differences include changes in initialization, file I/O and output work. They cannot isolate parser time. The static rattleprobe handles a narrow MP4 subset. The distribution build of ffprobe dynamically loads a much broader media stack.
- Median uses the middle pair and p95 uses the 48th sorted sample. Memory is the maximum child `wait4` high-water mark per row. The identical 152 KiB values may reflect the launcher's inherited footprint and kernel accounting granularity. They cannot resolve small changes in allocations.
- A [separate verified driver](reads.rt) calls the same `probe::inspect` and reports `Walker::bytes_read`. Its JSON must match too. ffprobe supplies its AVIO byte count with `-v debug`. The counters include repeat reads and reflect different buffering strategies. Neither measures physical disk traffic. Diagnostic runs are untimed.

## Environment and inputs

Measured on Debian 13.7, Linux 6.18.64 x86-64, AMD EPYC 9V74, nine visible CPUs, 10,206,448 KiB RAM, Python 3.12.16. The [source revision](https://github.com/Dygitz/RattleAV/tree/05d38077ddabea2ad270a0939ee2265c71a8283f) used the pinned Rattle 3237c149 toolchain with the [standard theorem and verdict flags](../scripts/toolchain.sh), two compiler threads and no additional optimization flags. GCC 14.2.0 built the launcher with `-O2 -Wall -Wextra`. FFmpeg and ffprobe came from Debian 7.1.6-0+deb13u1. Run `ffprobe -version` for package configuration.

| File | SHA-256 |
| --- | --- |
| rattleprobe | `75a4910ac0cc35528d64117f036a329e23cbec47439aec584219aa02df1ffc81` |
| ffprobe | `026397cbb06826b42acfaf121526b77b4b08645ef4dd394a43ac0d0b8233f5b1` |
| pair-front.mp4 | `65da988d1aa1e7fbdc2422c23c2a012d5fcc39d8f29c5467b1fb1d36a37384ed` |
| pair-end.mp4 | `cb1e60380de15ee2073bda14f0800ab97220ac178e106e5c348824054361d74d` |
| large-front.mp4 | `0e7e9a6c3aad3d5a3bbf0a9bcc6176f2e9d635865237e5f649f72f951769d84d` |
| large-end.mp4 | `ffe8cd3c41bb811469e9b3707dcb731a234deb5a615a10b0e2ae7002e43d2256` |
