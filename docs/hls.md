# Package a local HLS presentation

Use the [built CLI](toolchain.md) to copy fragmented H.264 video with optional
AAC-LC audio into a new local directory. The first command generates a four-segment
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

To include audio, generate a three-segment example with a silent AAC track.
The packager automatically keeps both tracks in each segment.

```sh
ffmpeg -f lavfi -i testsrc2=s=160x96:r=25 -f lavfi -i anullsrc=r=48000:cl=stereo \
  -map 0:v -map 1:a -t 2.52 -c:v libx264 -threads:v 1 -bf 0 -g 25 -sc_threshold 0 \
  -video_track_timescale 90000 -c:a aac \
  -movflags +empty_moov+default_base_moof+frag_keyframe av.mp4
build/rattleav -i av.mp4 -c copy -f hls av-presentation
ffprobe -v error -show_streams av-presentation/index.m3u8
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
in order. Two additional presentations exercise opposite track orders and
both audio rates. Tests compare compressed sample hashes, flags, sizes,
decode and presentation times by track, reassemble packet sequences from
individually initialized fragments and compare playlist YUV and PCM with
the source decode. Run the [full suite with fixtures](toolchain.md) to repeat
these checks.

## Library API

Call [`hls::plan(&mut walker)`](../src/hls.rt) on a stable, seekable
fragmented MP4. The resulting plan contains the initialization byte range,
the video timescale, a vector of segments and the complete playlist text.
Every range uses absolute offsets in the input and excludes its end.
Each segment carries its byte range, fragment sequence number and duration
in video ticks.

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
  and `mvex` after all tracks. The initialization file ends with `moov`.
- Require one track of local, unencrypted [AVC](avc.md) video with one
  `avc1` entry, four-byte NAL lengths and a single SPS and PPS in `avcC`.
  Require PPS ID 0.
- Optionally include one local, unencrypted `mp4a` track with [AAC-LC](aac.md)
  in mono or stereo. Its timescale must equal the sample rate, 44,100 or
  48,000 Hz. Require 1,024 samples per frame. No alternate renditions.
  The tracks may appear in either order.
- Accept at most 4,096 consecutive `moof` and `mdat` pairs, optionally
  followed by a final `mfra` index that is discarded. Each `tfhd` uses
  `default-base-is-moof` so moving the pair preserves the run offsets.
  Each fragment must contain one track fragment per initialized track.
  Samples may be interleaved but must cover the payload exactly once in
  per-track decode order. The reader routes each by track ID.
- Decode time starts at zero, agrees with presentation time and advances
  by each packet duration without gaps. The first `mfhd` sequence number
  becomes `EXT-X-MEDIA-SEQUENCE`. Each subsequent number increases by one.
- The first video sample of each segment is a sync sample with a reference IDR slice.
  This resets the reference pictures for a conforming input. Each video sample
  has one slice starting at macroblock zero, with an I or P slice type and
  PPS ID 0. An IDR must be intra coded. Only SEI, access unit delimiters
  and filler may accompany the slice, with at most 64 NAL units per sample.
  A sync flag alone cannot qualify a predicted picture as a boundary.

The planner checks NAL framing and the slice header prefix. It assumes a
valid coded stream beyond these checks. In particular, it does not decode
the macroblocks or check all parameter dependencies. A damaged slice can
still pass these metadata checks.

## Synchronization

Each track starts at zero on its own clock. Every packet must start exactly
where the previous one ended in that clock. AAC packets must be marked sync
and advance by 1,024 ticks, except the last one, which can be shorter.
Preserve encoder priming as represented in the source timeline. Do not
discard an initial packet or synthesize a delay. Edit lists and separate
gapless playback instructions are outside this subset.

The playlist follows the video IDRs. At every fragment end, including the
last, the audio endpoint must be within one AAC frame of the video endpoint
in either direction. This allows a packet to straddle the ideal cut.
For video ticks `V` at rate `v` and audio ticks `A` at rate `a`, the
`synchronized` contract checks both inequalities of
`|V × a − A × v| ≤ 1,024 × v` using 128-bit products. The comparison uses
cumulative times, so small errors cannot grow unchecked across segments.

In the 48 kHz example, FFmpeg extends the first video sample from 3,600 to
5,520 ticks to account for 1,024 audio ticks of priming. The last audio
packet spans only 128 ticks. The video ends at 228,720 / 90,000 seconds,
matching the audio end of 121,984 / 48,000 seconds. Some demuxers report
nominal packet lengths. The tests use differences between timestamps and
the final stream endpoint to recover stored durations. These checks rely
on the declared AAC clock and do not verify the compressed audio syntax.

## Durations and proof coverage

The VOD playlist uses version 7, `EXT-X-MAP` and an end marker. Video-only
playlists also declare `EXT-X-INDEPENDENT-SEGMENTS`. With audio, the planner
still checks video IDRs but omits that declaration because AAC sync flags
alone cannot establish a fresh decoder's overlap state.

The planner rounds cumulative video time to the nearest microsecond,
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
