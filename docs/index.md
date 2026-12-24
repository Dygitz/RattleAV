# Index compressed MP4 samples

The [byte index](../src/index.rt) locates every compressed sample for one track in decode order. It reads the sample tables and top-level box headers without reading the media payload. A sample remains in the index even if an edit hides it during playback.

## Use the iterator

Pass a track from [`movie::read`](../src/movie.rt) and keep the same walker on a stable, seekable file throughout. Construct one index per track. The driver in [tests/index](../tests/index/main.rt) shows the full error handling.

```rattle
let mut samples = index::read(walker, track)?;
let count = samples.count();
while let Some(item) = samples.next(walker)? {
    println!("{} {} {}", track.id, item.offset, item.size);
}
```

`count()` returns the original sample count, even after advancing. `stbl()` supplies the validated sample table span for a timing reader. A successful `next` yields an absolute byte offset and a positive byte count. At exhaustion it returns `Ok(None)` on every call.

Construction checks the table shapes and compares the expanded chunk map against the size count. **Offsets and individual sizes are checked lazily.** An error may follow a valid prefix. A writer must finish checking every track before committing output. To validate without retaining the samples, exhaust each index and open a fresh one for the copy pass.

## How the three tables fit together

| Box | Accepted form | Checks |
| --- | --- | --- |
| `stsc` | One or more runs for a nonempty track | Start at chunk 1, increase strictly, stay within the chunk count, and use a positive number of samples per chunk. |
| `stsz` | One fixed size, or a zero default followed by one 32-bit size per sample | Require the exact payload length. Reject individual zero-byte samples as unsupported. |
| `stco` or `co64` | Exactly one table of absolute chunk offsets | Read one 32-bit or 64-bit offset at the beginning of each chunk. Reject positions above the signed 64-bit file offset limit. |

For example, take chunks starting at 100, 130 and 160. The runs `(1, 2, 1)` and `(3, 1, 1)` give two samples in each of the first two chunks and one in the last. With sizes 5, 7, 9, 4 and 6 the five offsets are **100, 105, 130, 139 and 160**. The next chunk starts at the recorded offset regardless of the previous sample end. Other tracks may occupy the gaps.

An empty track requires all three counts to be zero. Each table must have version and flags zero. Missing or duplicated required tables and simultaneous `stco` and `co64` are malformed. The compact size table `stz2` is unsupported, even alongside `stsz`. The [sample description reader](sample.md) requires one local description. A description index of zero is malformed and switching to a different description is unsupported. Codec parameter validation remains the responsibility of the codec readers.

## What the verifier checks

- `run` normalizes the one-based table to a nonempty half-open interval inside the chunk count. Its samples-per-chunk value is positive. `check_count` multiplies two 32-bit counts in 64 bits and subtracts each contribution from the remaining sample budget only when it fits. Leftovers and excesses are rejected.
- At a new chunk, the reader searches the ordered list of top-level media payloads by their end offsets. The candidate stays fixed throughout the chunk. The postcondition of `Index::next` identifies the candidate as a member of the original media list with type `mdat` and depth one. Every returned range satisfies `payload.start ≤ offset < offset + size ≤ payload.end ≤ file_end`. The new byte cursor equals that sum, and the sample position advances by exactly one without exceeding the count.
- The proof assumes the captured spans describe the same stable file. It does not establish that the OS returned the intended bytes, that every packet decodes, or that different chunks or tracks never reuse bytes. Reconstruction of the full table mapping is tested against independent packet locations. See the [parser proof map](proof-coverage.md) for the lower-level contracts.

Storage per active index grows with top-level `mdat` boxes. The iterator keeps a single cursor and visits size and offset rows on demand. Chunk lookup uses binary search. There is no per-sample allocation or fixed cap on the number of top-level boxes.

## Reproduce the checks

From the repository root, follow the [toolchain guide](toolchain.md) and [fixture instructions](../fixtures/README.md), then run

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

The [synthetic tests](../tests/index/check.py) cover changing chunk runs, inconsistent counts, overflow, header and payload boundaries, multiple media boxes and out-of-order physical offsets. The [ffprobe comparison](../tests/index/reference.py) checks track IDs, packet positions and sizes with edits ignored. It includes interleaved variable-size audio/video samples and a sparse file with constant-size AAC samples addressed beyond 4 GiB via `co64`.
