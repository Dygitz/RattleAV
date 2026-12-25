# Trim an AVC MP4 without re-encoding

Choose a sync IDR picture as the first frame and an exact sample boundary as the end. The interval includes the start and excludes the end. For example, the following command copies frames 25 through 58 of a suitable 25 fps video, numbering frames from zero.

```sh
build/rattleav -i input.mp4 -ss 1 -to 2.36 -c copy clip.mp4
```

Use both options in that order. Times are absolute seconds from the beginning of the input, in decimal with a leading digit and up to six fractional digits. The end can be the end of the last sample. The command rejects a cut if either endpoint needs rounding, including to a nearby keyframe. The first output frame has DTS and PTS zero.

## Input limits

- Supply one ordinary, self-contained MP4 with one `avc1` video track. For a compatible video track in a multi-track file, [copy that track](copy.md) to a separate file first. Trim does not accept `-map` or `-f`.
- The media duration must equal the sum of positive sample durations. Decode and presentation times must match throughout. The movie and track header durations must cover the media exactly, rounding up to a whole movie tick. An optional unit-rate edit must describe the whole track from zero, without delay.
- Use the supported [AVC configuration](avc.md) with four-byte NAL lengths, one SPS and one PPS with ID zero. Each copied sample must contain a single I or P slice starting at macroblock zero and using PPS zero. Every copied sync sample must have an IDR slice. Access unit delimiters, SEI and filler are allowed, with up to 64 NAL units per sample.
- Encryption, track references, auxiliary sample offsets and sizes, sample dependency tables and sample groups are unsupported. The [writer limits](writer.md) apply. Keep the input unchanged during the operation.

The [planner](../src/edit.rt) checks all packet ranges and timing, then uses the selected sample sizes, durations and sync flags to build a new timeline. The [writer](../src/writer.rt) copies the compressed samples in decode order, emits one chunk per sample, rebuilds timing and sync tables, replaces all three header durations and omits the original edit list. Metadata outside the writer's supported subset can be lost.

The [copy publication and exit rules](copy.md) apply. Use a new output name. Invalid option syntax and empty or reversed intervals return 2. A valid time outside the track, a non-IDR start, a partial sample or an unsupported track returns 5. Rejection leaves no partial destination.

## Verification

The Rattle contracts for `exact`, `advance` and `movie_ticks` check exact conversion from microseconds, containment of each accepted sample, strictly increasing contiguous output time relative to the cut, and upward rounding of the movie duration. These are local arithmetic guarantees. Slice checks inspect framing and prefix fields only. Decodability, complete file interpretation and filesystem behavior rely on valid compressed data, testing and host behavior.

[The tests](../tests/test_trim.py) exercise variable durations, both header widths, unsafe cuts and destination collisions. With the [fixture tools](../fixtures/README.md) enabled, they generate a 90 kHz AVC input, compare packet hashes, sizes, flags and timestamps with ffprobe, and compare decoded frames byte for byte with FFmpeg.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated python3 -B tests/test_trim.py build/rattleav
```
