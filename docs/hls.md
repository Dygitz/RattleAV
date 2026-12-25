# Package a local HLS presentation

Use the [built CLI](toolchain.md) to copy one fragmented H.264 video track
into a new local directory. The first command below generates a four-segment
example with FFmpeg and libx264. The last two inspect and decode the
result. The packager itself works offline without FFmpeg.

```sh
ffmpeg -f lavfi -i testsrc2=s=320x180:r=30000/1001 -frames:v 119 \
  -c:v libx264 -threads:v 1 -bf 0 -g 37 -sc_threshold 0 \
  -movflags +empty_moov+default_base_moof+frag_keyframe fragmented.mp4
build/rattleav -i fragmented.mp4 -c copy -f hls presentation
ffprobe -v error -show_streams presentation/index.m3u8
ffmpeg -v error -xerror -i presentation/index.m3u8 -f null -
```

Keep the input and output parent stable. The [CLI](../copy/package.rt)
validates the full plan before creating a private sibling directory,
copies ranges in 64 KiB chunks and syncs each file. On Linux it publishes
the directory with one `renameat2` using `RENAME_NOREPLACE`. Existing
destinations, including empty directories, fail with status 3. On ordinary
write or rename failures it attempts to remove the staged files. A hard
interruption can leave a sibling named `presentation.rattleav-PID`.
Publication does not guarantee crash durability.

The [CLI tests](../tests/test_hls.py) compare all 119 packet hashes, sizes,
flags and timestamps from ffprobe before and after packaging. They decode
the playlist and also start a new FFmpeg process for each segment with
only its initialization bytes. Both paths must return the source pixels
in order. Run the [full suite with fixtures](toolchain.md) to repeat this.

## Library API

Call [`hls::plan(&mut walker)`](../src/hls.rt) on a stable, seekable
fragmented MP4. The resulting plan contains the initialization byte range,
the track timescale, a vector of segments and the complete playlist text.
Every range uses absolute offsets in the input and excludes its end.
Each segment carries its byte range, fragment sequence number and duration
in track ticks.

Write the initialization bytes to `init.mp4`, then each segment to
`seg-N.m4s` where N is its decimal sequence number. Publish the playlist
as `index.m3u8` in the same directory. Its relative references work offline.
The output uses one existing fragment per segment and leaves the compressed
samples unchanged.

## Accepted input and independence

This subset of [HLS fragmented MP4](https://www.rfc-editor.org/rfc/rfc8216.html#section-3.3)
uses the [fragment reader](fragments.md) with additional requirements.

- The file starts with `ftyp` listing `iso6` among its compatible brands,
  immediately followed by `moov`. The `ftyp` payload is at most 1,024 bytes.
  Require a version 0 movie header, zero movie, track and media durations,
  and `mvex` after the only track. The initialization file ends with `moov`.
- The track contains local, unencrypted [AVC](avc.md) video with one
  `avc1` entry, four-byte NAL lengths and a single SPS and PPS in `avcC`.
  Require PPS ID 0. There is no audio or alternate rendition.
- Accept at most 4,096 consecutive `moof` and `mdat` pairs, optionally
  followed by a final `mfra` index that is discarded. Each `tfhd` uses
  `default-base-is-moof` so moving the pair preserves the run offsets.
  The samples must fill the payload exactly in decode order.
- Decode time starts at zero, agrees with presentation time and advances
  by each packet duration without gaps. The first `mfhd` sequence number
  becomes `EXT-X-MEDIA-SEQUENCE`. Each subsequent number increases by one.
- Every segment begins with a sync sample containing a reference IDR slice.
  This resets the reference pictures for a conforming input. Each sample
  has one slice starting at macroblock zero, with an I or P slice type and
  PPS ID 0. An IDR must be intra coded. Only SEI, access unit delimiters
  and filler may accompany the slice, with at most 64 NAL units per sample.
  A sync flag alone cannot qualify a predicted picture as a boundary.

The planner checks NAL framing and the slice header prefix. It assumes a
valid coded stream beyond these checks. In particular, it does not decode
the macroblocks or check all parameter dependencies. A damaged slice can
still pass these metadata checks.

## Durations and proof coverage

The VOD playlist uses version 7, `EXT-X-MAP`, `EXT-X-INDEPENDENT-SEGMENTS`
and an end marker. It rounds cumulative time to the nearest microsecond,
with ties rounded up, then subtracts consecutive rounded endpoints. Three
one-third-second fragments give `0.333333`, `0.333334` and `0.333333`.
Their sum is exactly one second. A duration that rounds to zero between
endpoints is rejected. The target duration is the largest segment duration
rounded up to whole seconds.

The `step` contract proves exact byte and clock advances, agreement with
DTS and PTS, and containment of each accepted sample in the remaining
payload. The `elapsed` contract uses the [clock conversion](timing.md)
to prove the endpoint difference. The `ceiling` contract proves the
smallest whole-second upper bound for one displayed duration.
[Planner tests](../tests/hls/check.py) check the association of those
values with the playlist and byte ranges, including 64-bit decode times
and rejections at later boundaries. Playlist serialization, publication
and independent playback remain test claims.
