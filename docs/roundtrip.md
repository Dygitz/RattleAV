# What a lossless stream copy preserves

For every supported input track, the output must have the same track ID, movie order, codec and decoder configuration. In decode order, it must contain the same number of samples with the same boundaries, compressed bytes, flags, decode times, presentation times and durations. Preserve preroll and edit timing. File headers, offsets, chunk grouping and the interleaving of different tracks may change. See the [writer's metadata policy](writer.md#metadata-policy) for the boxes retained.

Compare times as exact rational seconds. Multiply each integer DTS, PTS and duration by the time base of its own stream. For example, −1,024 ticks at 48,000 Hz equals −2,048 ticks at 96,000 Hz. A shift of even one tick matters. Sorting by PTS would lose the decode order of reordered frames.

## The checked composition

The [AnTT theorem `roundtrip`](../tests/writer/specs/Lib.antt) covers the sample order and payload part of this contract. It takes any file, a list of source ranges for **one track in decode order**, and a prefix and suffix for the new file. The prefix can include the headers and earlier tracks. The suffix can include later tracks and the movie box. The source ranges need not be adjacent or sorted by physical position.

Each input range must fit in the file. Each size must fit in 32 bits and each planned output start must fit in the chosen 32-bit or 64-bit chunk offset field. Under these conditions the theorem proves the following equality of **lists of byte strings**, including the empty list.

```text
ps = plan (length prefix) samples
read (prefix ++ emit file ps tail) (index wide ps) ≡ read file samples
```

Here `plan` assigns contiguous output positions, `emit` concatenates the source slices followed by the suffix, and `index` decodes the big-endian offset and size for each one-sample chunk. The proof proceeds by induction on the list.

1. `short_word` and `long_word` show that decoding each in-range field recovers its value. `slice_length` shows that the first source slice has exactly the declared size.
2. `extract` shows that skipping the prefix and taking that many bytes recovers precisely the first sample, regardless of the following bytes.
3. Extending the prefix by that sample moves its end to the next planned start. Apply the induction hypothesis to the remaining samples, then prepend the recovered first sample. Equality retains every boundary and occurrence, even for repeated payloads.

The [production writer](../src/writer.rt) uses the same definitions in checked postconditions. On success, `place` returns exactly `specs.placement` and `push_sample` appends that placement to the unchanged previous sequence and advances the cursor to its end. `append`, `word` and `chunk_offset` prove the bytes appended to the metadata buffer, using `specs.encode` for the size and offset fields. `narrow` proves the short offset conversion is exact. The [packet iterator](packets.md#what-the-verifier-checks) separately checks advancement, sample containment and timestamp arithmetic.

## Conditions outside the theorem

Apply the theorem once per track after successful planning and writing under the [writer's input and resource limits](writer.md). The connection to complete MP4 files depends on the following assumptions.

- The input stays stable. Its [index](index.md) describes the intended samples, and the loops visit every packet once in decode order and associate each track with its own slice of the plan.
- The writer frames the boxes correctly, emits the size and offset fields in plan order and selects one sample per chunk. The output reader maps those fields back to the same track and interprets them as the modeled ranges.
- The caller supplies a fresh, separate output at position zero. Buffered reads, writes and file publication transfer exactly the indicated bytes, in order, without concurrent changes.
- The retained configuration, sync, timing and edit boxes have the intended meaning to the demuxer. The composition theorem does not establish their interpretation or equality of playback times.

These assumptions cover real file I/O, track mapping and the code that connects the checked steps. See also the [proof map](proof-coverage.md).

## Independent checks

[Compare a pair of files](../fixtures/roundtrip.py) using ffprobe with edit lists ignored and again with edits applied. Checking both views catches stored samples hidden by an edit. Each view checks track identity and order, codec and configuration digest, then packet count, SHA-256 payload digest, size, flags, skip and discard side data and exact rational times in each stream's decode order.

```sh
python3 -B fixtures/roundtrip.py INPUT.mp4 OUTPUT.mp4
```

To reproduce the proof and the [stream copy tests](../tests/test_roundtrip.py), follow the [toolchain setup](toolchain.md) and [fixture guide](../fixtures/README.md), then run from the repository root.

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

With an existing build, rerun just the comparison suite using `python3 -B tests/test_roundtrip.py build/rattleav fixtures/generated`. Negative controls remove the last sample, redirect a sample to its predecessor while keeping the count unchanged, change a duration and shift a composition timestamp by one tick. Each altered file must fail for the expected reason.
