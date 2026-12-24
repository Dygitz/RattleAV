# Recover packet timing and sync samples

The [packet iterator](../src/packets.rt) joins a track's [byte index](index.md) to its timing tables. Each result describes one compressed sample in decode order. A decoder can need a future frame before it can display an earlier one, so presentation timestamps may move backwards in this order.

## Use the iterator

Use the same walker and stable input file throughout. Pass the movie timescale and a track obtained from [`movie::read`](../src/movie.rt). The [test driver](../tests/packets/main.rt) shows how to visit every track.

```rattle
let mut packets = packets::read(walker, movie_scale, track)?;
while let Some(packet) = packets.next(walker)? {
    println!("{} {} {} {}", packet.sample.offset, packet.sample.size, packet.dts, packet.pts);
}
```

`count()` returns the original sample count. Construction checks the timing runs and sync list before emitting any packets. The byte index validates individual sample positions and sizes lazily. Discard the iterator on error and finish checking every track before committing output. Timing uses constant additional space per track, keeping the current runs and next sync number. It reads the tables twice without allocating an entry per sample.

## Decode and presentation clocks

All times in a packet use the track's `mdhd` timescale. `decode` starts at zero and accumulates the preceding sample durations. The signed composition `offset` selects when the sample is displayed relative to its decode time. The absolute byte position is `sample.offset`.

| Box | Interpretation | Checks |
| --- | --- | --- |
| `stts` | Each run repeats an unsigned `duration`. Zero duration is preserved. | Require version 0, positive run lengths and an exact match with the byte index count. |
| `ctts` | Each run repeats a composition offset. Version 0 uses unsigned 32-bit values. Version 1 uses signed two's complement. Absence means zero. | If present, positive run lengths must cover exactly the same samples, even when run boundaries differ from `stts`. |
| `stss` | Version 0 lists one-based sync sample numbers. Absence means all samples are sync. An empty list marks none. | Numbers must increase strictly and lie in the track's sample range. |

Each table must have zero flags, exact length and a unique occurrence. The reader subtracts each run length from the remaining sample budget, rejecting excess runs and leftover samples. An empty track needs an empty `stts` and no rows in either optional table.

## Edits and preroll

The [shared edit reader](../src/timing.rt) accepts no edits or one unit-rate media edit, optionally preceded by a single empty edit. It handles both 32-bit and 64-bit lists. Other rates and sequences are unsupported. Rescale the initial delay from movie ticks to media ticks [to nearest, ties up](timing.md). Subtract the media start directly in media ticks. Without edits both values are zero.

- `dts = decode + delay − media_start`
- `pts = dts + offset`

The iterator preserves every stored sample and its full duration. It does not clip, drop or duplicate samples to simulate playback. With 1,024 AAC priming ticks and no gap, the first two 1,024-tick packets have DTS values −1,024 and 0. The media segment duration limits presentation during playback and stays in the edit metadata.

## What the verifier checks

The constructor starts the decode clock and sample positions at zero, tying the packet count to the byte index. Each successful `Packets::next` returning a packet proves that both positions advance by one, `packet.decode` equals the previous clock, and the new clock equals that value plus `packet.duration` without wrapping. The end result requires the full count and leaves the clock unchanged. The postcondition also carries the byte index's top-level `mdat` containment guarantee through to the returned packet.

The verifier checks the signed and unsigned branches of `composition` and the two timestamp equations above. Decode accumulation uses checked 64-bit unsigned arithmetic. Edited DTS and PTS use signed 128-bit arithmetic to accommodate preroll, large offsets and delays. The proof relates successive results to their returned durations. The on-disk interpretation of the runs, sync flags and edit selection is checked with examples. See the [proof map](proof-coverage.md) for file I/O assumptions.

## Reproduce the checks

Run these commands from the repository root with the [build prerequisites](toolchain.md) and [FFmpeg fixture tools](../fixtures/README.md).

```sh
python3 -B fixtures/generate.py --local
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```

The [synthetic checks](../tests/packets/check.py) exercise run boundaries, extreme offsets, edits and malformed tables. The [live comparison](../tests/packets/reference.py) checks track ID, DTS, PTS, duration, sync flag, byte offset and size for reordered H.264 with AAC, variable frame durations and signed composition offsets. In the signed fixture the minimum offset is −3,600 ticks. ffprobe shifts the starting DTS to −3,600 while the file's decode timeline starts at zero. The comparison restores 3,600 ticks to ffprobe DTS only for that fixture. It checks the original origin and negative offset and leaves PTS unchanged.
