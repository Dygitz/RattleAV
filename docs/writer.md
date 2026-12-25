# Write a deterministic MP4

The [writer](../src/writer.rt) takes an ordinary local MP4 and produces a new file containing all or selected tracks. It copies compressed samples in track order, preserving decode order within each track. Physical interleaving, gaps, chunk grouping and file offsets can change. Nothing is decoded or encoded.

## Plan before opening the output

Call `writer::plan(&mut walker, false)` on a stable, seekable input. The planner validates all movie headers, codec descriptions, edits, [byte ranges](index.md) and [packet tables](packets.md). It consumes every packet before it returns, so a bad last sample prevents the caller from starting the output. A track-specific error identifies the one-based ordinal in movie order. The original track IDs in the output are unchanged.

Use the same walker for `writer::write(&mut walker, &plan, &mut file)`. Supply a separate, newly created regular file at offset zero. Keep the input stable until the last read. If a read or write fails, the caller must discard the partial file. The [test driver](../tests/writer/main.rt) illustrates the two calls.

## Explicit stream maps

`writer::plan_mapped(&mut walker, false, &[1, 0])` plans source stream 1
followed by stream 0. The index slice contains distinct zero-based
`u32` values. An empty slice means all tracks in input order and matches
`writer::plan`. Header parsing always covers every track. With a nonempty
map the writer checks codec, edits, payload tables and metadata only for
the selected tracks. It rejects missing or repeated streams with
`InvalidMap(index)`. The one-based diagnostics for track errors always
refer to the original position.

The [CLI tests](../tests/stream_copy.py) exercise both movie header
widths, duration overflow, unknown duration and output refusal. With
fixtures enabled, they generate a longer video with B-frames alongside
shorter AAC audio. The [round-trip comparator](../fixtures/roundtrip.py)
checks configuration hashes, IDs and packet data against the requested
tracks in both stored and edited views.

## Output layout

| Box | Layout |
| --- | --- |
| `ftyp` | 32 bytes. Major brand `isom`, minor version 512, compatible brands `isom`, `iso2`, `avc1`, `mp41`. |
| `mdat` | One 16-byte extended header followed by the samples, with no padding. The first payload byte is at offset 48. |
| `moov` | Rebuilt movie, tracks and tables with 32-bit box lengths. It starts at the exclusive end of the media data. |

For example, if the first track has sample sizes 2 and 3, and the second has a single 4-byte sample, the new chunk offsets are 48, 50 and 53. The media box occupies 25 bytes including its header, so the movie box begins at 57.

Each sample is one chunk. For a nonempty track, a single `stsc` run selects description 1 for every chunk. The new `stsz` lists each individual size. An empty track has empty mapping, size and offset tables. The writer uses `stco` when the exclusive media end fits in 32 bits and `co64` otherwise. Passing `true` as the second planning argument forces `co64` for all tracks, including short test files.

## Metadata policy

The input must satisfy the [supported codec and edit restrictions](rattleprobe-v0.1.md#supported-inputs), with one local sample description and ordinary sample tables.

- When omitting tracks, replace only the duration field of `mvhd` with
  the maximum retained `tkhd` duration in movie ticks. An unknown value
  propagates. A finite value that cannot fit without colliding with the
  original version's all-ones sentinel rejects the copy. Reordering all
  tracks leaves `mvhd` unchanged.
- Otherwise preserve the `mvhd`, `tkhd`, `mdhd` and `hdlr` payloads, including clocks, IDs, language, track matrix and stored creation times. Preserve the optional `edts/elst`. Write no new wall-clock values.
- Require a 12-byte `vmhd` payload with version 0 and flags 1 for video, or an 8-byte `smhd` payload with version and flags 0 for audio. Reject a conflicting media header.
- Preserve `dinf/dref`, `stsd` including codec-specific children, and `stts`. Keep `stss`, `ctts`, `sdtp` and roll recovery `sgpd` and `sbgp` when present. Group bodies and dependency bytes are opaque beyond the check for grouping type `roll`.
- Reject fragments, protected sample entries, external references, track references (`tref`), `senc`, `saio`, `saiz` and other sample group types. A rejected track fails the whole operation.
- Outside the retained payloads, omit unlisted boxes, including free space, user metadata and private extensions. Do not rely on the writer to preserve arbitrary metadata or validate every field of an opaque box.

## Bounds and evidence

The planner stores one placement per sample and the rebuilt movie box, capped at 4,194,304 samples in total and 128 MiB of output movie metadata. Payloads are copied through a 64 KiB buffer. File positions must fit in signed 64 bits. These are limits of this implementation. The standard library can still exhaust memory.

The verifier checks the following arithmetic in production code.

- `stream_number` proves the selected index is in bounds and the diagnostic ordinal is exactly one higher. `longest` returns the larger of two durations and `duration32` preserves finite ticks or translates the unknown sentinel. Tests check the association between map entries and output tracks.
- `place` preserves the source offset, planned output position and positive size. Its exclusive end equals position plus size. Both ranges fit the file-position domain.
- `room` checks metadata growth, `box_size` checks that adding the encoded size to the box start yields the actual end, and `narrow` proves that a converted chunk address is exact.
- `media_size` includes the extended header and proves the media box ends at the planned movie start. The complete file length, including the movie metadata, fits the output domain.

The offset and size tables consume the same placement records as the payload loop. The loop checks its cursor against each planned start and the final end. These arithmetic contracts alone do not prove that the operating system transfers the requested bytes or that a separate parser interprets every serialized box as intended.

## Reproduce the checks

Follow the [toolchain instructions](toolchain.md) and [fixture guide](../fixtures/README.md), then run the following commands from the repository root.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

The [independent layout tests](../tests/writer/check.py) decode the new chunk tables and compare the bytes at each address against the input samples. They exercise both offset widths, interleaving, multiple media boxes, empty tracks, an input ending with a size-zero media box, a sample spanning several buffers and a sparse input beyond 4 GiB. Repeating the same transformation must reproduce identical bytes. The generated-file check reopens both output layouts with ffprobe and compares packets by track.
