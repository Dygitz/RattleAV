# Reading movie and track headers

Call [`movie::read(&mut walker)`](../src/movie.rt) on a stable, seekable file.
It requires one movie and at least one local media data box. The
[walker](../src/boxes.rt) checks top-level siblings on both sides of the
movie and skips media payloads. A top-level `moof` or movie-level `mvex`
signals a fragmented file, which falls outside the [v0.1 contract](rattleprobe-v0.1.md).

## Choosing a clock and a track

The position in `Movie.tracks` is the stream index. If a file places audio
track 71 before video track 4, stream 0 has ID 71 and stream 1 has ID 4.
The reader rejects zero or repeated IDs, an empty track list, zero timescales,
and missing or duplicate required headers. It accepts multiple tracks of
the same supported handler type and rejects the whole movie for any other
handler type.

| Header | Fields retained | Units |
| --- | --- | --- |
| `mvhd` | `Movie.timescale`, `Movie.duration` | Movie ticks per second and movie ticks |
| `tkhd` | `Track.id`, `Track.track_duration` | Original ID and movie ticks |
| `mdhd` | `Track.timescale`, `Track.duration`, `Track.language` | Media ticks per second, media ticks and the raw packed language word |
| `hdlr` | `Track.handler` | Big-endian FourCC for `vide` or `soun` |

The first three headers accept versions 0 and 1. An all-ones duration at
the declared width becomes `None`. Zero remains `Some(0)`. The media handler
must have version 0. The reader checks fixed header sizes and skips names
and other unused fields. It preserves the `trak` and `mdia` payload spans so
later stages can read edits and sample descriptions with the same walker.

These are raw declarations. For example, the generated audio track has
49,024 ticks at 48 kHz in `mdhd`. Its edit selects 48,000 ticks for presentation.
This stage leaves edit interpretation, media reference validation, and codec
recognition to later stages.

## Bounds and proof coverage

`Walker::child` checks immediate sibling headers, including siblings after
the requested child. It returns an optional unique payload. Its postcondition
places a returned span inside its parent at the next depth. `read_at` takes
an offset relative to a payload and checks the complete request before seeking.
On success the proved upper bound is
`parent.start + offset + buffer_length <= parent.end <= file_length`.
The byte counter includes completed payload reads as well as header reads.

The track reader proves containment of the media span in the supplied track,
a positive track ID and a positive media timescale. The movie reader proves
a positive movie timescale and a nonempty track list on success. The duration
helper proves when a sentinel becomes unknown. File behavior, field offsets,
track order, and duplicate detection are checked by tests. The proofs assume
the file stays stable and do not establish full MP4 conformance.

## Checks

Run `bash scripts/verify-smoke.sh` as described in the [toolchain guide](toolchain.md).
The [movie tests](../tests/movie/check.py) build synthetic header trees with
Python alone. Several short fields and nested boxes sit immediately before a
valid sibling to catch reads across track boundaries.

To include the [nine generated files](../fixtures/README.md), run these commands
from the repository root with the pinned FFmpeg build.

```sh
python3 fixtures/generate.py
RATTLE_FIXTURES=fixtures/generated bash scripts/verify-smoke.sh
```
