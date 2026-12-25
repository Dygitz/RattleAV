# Extract synchronized video and audio

Use [rattleprobe](../README.md#inspect-streams) to find the zero-based
stream indices in an ordinary MP4. Map video first, then audio. The two
tracks must satisfy the [Baseline H.264](decode.md) and [AAC-LC](extract.md)
limits. Decode into a new directory on Linux.

```sh
build/rattleprobe -show_streams input.mp4
build/rattleav -i input.mp4 -map 0:0 -map 0:1 -f sync pair
```

Here stream 0 is video and stream 1 is audio. The command creates
`pair/video.yuv`, `pair/audio.wav` and `pair/timeline.jsonl`. Use the
timeline to play or process the files together. The YUV file itself has
no timestamps. The WAV carries the original sample rate and channels.
Decoding needs no external programs.

## Reproduce a flash and impulse check

After [building](toolchain.md), run the following from the repository root
with Python 3 and FFmpeg with libx264 installed. Use fresh names. The
[generator](../tests/test_sync.py) intentionally puts audio first. It
creates three white frames at 30000/1001 fps with an audio impulse at
the center of each. Video begins 100.1 ms after movie time zero.

```sh
python3 -B tests/test_sync.py --demo build/flashes.mp4
build/rattleav -i build/flashes.mp4 -map 0:1 -map 0:0 -f sync build/pair
python3 - <<'PY'
import json, pathlib, struct, wave
root = pathlib.Path("build/pair")
records = [json.loads(s) for s in (root/"timeline.jsonl").read_text().splitlines()]
with wave.open(str(root/"audio.wav")) as f:
    pcm = [abs(x) for x, in struct.iter_unpack("<h", f.readframes(f.getnframes()))]
pixels = (root/"video.yuv").read_bytes()
for r in records:
    if r["kind"] == "frame" and pixels[r["offset"]] > 200:
        samples = range(r["audio_start"], r["audio_end"])
        print(r["frame"], max(samples, key=pcm.__getitem__))
PY
```

The expected frame and peak sample pairs are (4, 12012), (23, 42442)
and (51, 87287). The first 4,805 audio frames play before any picture.
The final AAC packet contributes 40 frames. At the end of the video
509 more frames of silence are needed for playback.

## Read the index

Read the JSON objects in file order. All ranges are half-open. Parse
integers exactly, including timestamps larger than 2^53. A PCM frame
means one sample per channel.

| Kind | How to use the record |
| --- | --- |
| `clock` | `timescale` is ticks per second. `video` and `audio` are stream indices. `width` and `height` describe cropped YUV420P pixels. `rate`, `channels`, `audio_frames` and `leading_silence` describe the WAV, including any initial silence. |
| `frame` | Display the picture from `start` to `end` ticks. `frame` indexes the output and `source` indexes the stored video packets, both from zero. Read `bytes` bytes at `offset` in the YUV file. `keyframe` describes the compressed source. |
| `gap` | Display no picture during this interval. No pixels are stored. |
| `flush` | At `video_end`, release the last picture. Play the remaining WAV range once, even if empty. |

For every frame and gap, play WAV frames `[audio_start, audio_end)`
and then `silence` additional zero frames. For the flush record, play
only its WAV range. WAV positions count from the beginning of PCM data,
after the 44-byte header. Multiply by twice the channel count for byte
positions within that data. These ranges partition the entire WAV.
No picture is held past its endpoint and no synthetic tail is appended
to the WAV file.

## Timing and edit policy

The origin is movie time zero. The [audio extraction policy](extract.md#timeline)
applies leading silence, priming and the shortened last packet exactly once.
The WAV already includes the initial silence, rounded to the nearest
sample with ties up. Never insert it again. Decoding begins at the first
stored access unit for both tracks, even when the edit hides preroll.

Let M and V be the movie and video timescales. The common clock has
D = M × V ticks per second. A movie tick lasts V common ticks and a video
tick lasts M. For a packet use the sum of its unedited decode time and
signed composition offset as the first media boundary. Add the packet's
duration for the second. Convert each boundary t independently.

1. Subtract the video edit's media start and multiply by M.
2. Clip below zero and, for an edit, above its movie duration times V.
3. Add the empty edit's duration times V. Absent edits have zero start
   and zero delay. This preserves fractional video ticks in a delay.

Keep the visible part of each picture. Fully clipped pictures supply no
output pixels. Gaps are explicit. Overlapping or backward visible times
are unsupported. Require at least one visible picture and agreement with
the declared media duration when known. A track ending earlier than the
other never truncates it. Standalone [raw video](decode.md) continues to
emit all stored pictures and report timestamps in track ticks.

For audio rate R and common boundary T, use the nearest PCM boundary
`floor((2 × T × R + D) / (2 × D))`. The [clock contracts](../src/clock.rt)
prove monotonicity, error at most half a PCM frame per boundary and
duration error strictly below one PCM frame over **any** interval.
This includes the whole stream. Adjacent intervals reuse the same exact
boundary, so no per-frame error accumulates. The contract covers ordered
nonnegative ticks below 2^98, positive 64-bit D and rates through 96 kHz.
The AAC subset has narrower rate limits. The [clock tests](../tests/clock/check.py)
compare 132,570 intervals with an independent integer calculation.

## Publication and failures

Keep the input and destination parent stable. The command writes the
three files inside a private sibling directory, syncs them and publishes
the directory with Linux `renameat2` and `RENAME_NOREPLACE`. An error
cannot replace a destination or publish a partial set. Interruption can
leave a private staging directory. The command does not promise directory
durability across a power failure. Exit codes are 2 for usage, 3 for I/O,
4 for malformed inputs and 5 for unsupported features.
