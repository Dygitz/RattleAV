# Inspect fragmented MP4 packets

The [fragment reader](../src/fragments.rt) accepts an initialization movie followed by one or more media fragments. It returns tracks in movie order and packets in decode order within each track. No payload is decoded. The existing ordinary MP4 probe and stream copy commands continue to reject fragmented input.

- Call `fragments::read(&mut file)` on a [Walker](../src/boxes.rt) for a joined file. Offsets start at byte zero of that file.
- Call `fragments::read_segments(&mut init, &mut media)` with separate walkers when the initialization file ends at the end of `moov`. The media file can hold several fragments. Offsets start at byte zero of the media file.

Each track carries the original `id` and `timescale`. Each packet has a byte offset, size, DTS, PTS, duration and sync flag. Divide timestamps by the track's timescale to obtain seconds. The [example driver](../tests/fragments/main.rt) prints nothing until the complete input has passed validation.

## Supported boxes

An initialization movie must have at least one audio or video track, unique nonzero IDs, and one `mvex` with one `trex` for each ID. The reader reuses [track headers](movie.md) and [sample descriptions](sample.md). Require an empty `stsz`, no compact sample sizes, one self-contained AVC or AAC sample entry and no edits. This checks description framing without decoding codec configuration or exhaustively validating unused sample tables.

Each `moof` must have a unique `mfhd`, an increasing sequence number, and one or more `traf` boxes. The next top-level box must be its `mdat`. Top-level indexes and segment type boxes between pairs are skipped. A track can be absent from a fragment. A second `traf` for the same ID in that fragment is rejected. Within `traf`, require exactly one `tfhd`, one `tfdt`, and one or more nonempty `trun` boxes. Reject additional children, including encryption and auxiliary data. The reader caps a call at 64 tracks and 1,048,576 packets. It stores packet metadata, skips payloads and never allocates a buffer using an untrusted sample size.

## Resolving a run

1. Find the initialized track by `tfhd.track_ID`, regardless of the order of `trak`, `trex` and `traf`. Require description index 1. Start with the duration, size and flags in that track's `trex`. Override each field present in `tfhd` for this fragment only.
2. Use either an explicit 64-bit base address or `default-base-is-moof` pointing to the first byte of the enclosing box header. Reject both flags together or neither. The reader does not infer a base from another track. A run with `data_offset` starts at the base plus that signed 32-bit displacement. Otherwise the first run starts at the base and each later run resumes at the preceding run's exclusive end.
3. A per-sample field in `trun` overrides its corresponding default. First-sample flags apply only to the first sample of that run and cannot coexist with per-sample flags. A clear non-sync bit means sync. Require positive durations and sizes. Every payload must fit in the paired `mdat`.
4. Use the 32-bit or 64-bit `tfdt` as the initial DTS. Add each duration to advance this track's decode clock. The next fragment for that ID may leave a gap but cannot move the clock backward. PTS is DTS plus the composition offset, unsigned for `trun` version 0 and signed for version 1. A missing offset is zero.

For example, a `moof` beginning at byte 1000 with a relative displacement of 248 addresses byte 1248. A 17-byte sample ends at 1265. A second run without a displacement starts there. If the first DTS is 90,000 ticks and its duration is 3,600, the next DTS is 93,600. A composition offset of −120 moves only the presentation time.

## Proofs and reference checks

The `shifted` contract checks signed displacement arithmetic. The `advance` contract shows that the returned packet starts at the previous byte and time cursors, has positive lengths, stays within the supplied media range and advances both cursors by the exact size and duration. It also proves the PTS equation. `composition` checks the version-dependent interpretation. The [box walker](../src/boxes.rt) separately proves sibling bounds and progress.

Those local proofs assume the right track, fields and media range were selected. Routing, default precedence, timeline continuity, identification of the paired box and external file I/O remain outside the composition guarantee. The reader does not check for overlapping payloads or prove that the bytes form decodable access units.

Run the [tests](../tests/fragments/check.py) using the [pinned toolchain](toolchain.md) and [fixture prerequisites](../fixtures/README.md).

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

The generated comparisons use ffprobe packet positions, sizes, DTS, PTS, sync flags and clocks. Two video tracks with IDs 12 and 3 exercise multiple fragments and separate files. A second copy with video and AAC uses explicit bases. For the video-only cases durations come directly from ffprobe. For the gap-free, zero-origin AAC/video case the tests use differences between adjacent DTS values and the stream end for the last packet. FFmpeg 7.1.6 reports nominal durations of 3,600 and 1,024 ticks for the first video and last audio packet, while the muxed durations are 5,520 and 896 ticks respectively due to AAC priming and a short final audio packet. The reader reports the stored run durations.
