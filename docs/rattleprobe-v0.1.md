# rattleprobe v0.1 compatibility contract

This is the target for the [first milestone](https://github.com/Dygitz/RattleAV/milestone/1). It defines a subset of [ffprobe](https://ffmpeg.org/ffprobe.html) for reading MP4 metadata. A successful probe says nothing about whether every packet decodes.

## Invocation

```sh
rattleprobe -v error -show_format -show_streams -of json input.mp4
```

Pass one UTF-8 local path after the options. Select at least one of `-show_format` and `-show_streams`. Options may appear in any order, once each. The only verbosity and output settings are `-v error` and `-of json`, both defaults. Use `--` before a path beginning with a dash. A standalone `--help` prints usage to stdout and exits 0.

## Supported inputs

Read a seekable, unencrypted, non-fragmented MP4 with one movie (`moov`) and local media data (`mdat`). The movie may precede or follow the data. Read box headers and metadata, skipping media payloads. Accept version 0 and 1 movie, track and media headers.

- **Video** uses one `avc1` sample description per track and an `avcC` record with one H.264 sequence parameter set. Support 8-bit 4:2:0 Baseline, Constrained Baseline, Main and High profiles.
- **Audio** uses one `mp4a` sample description per track with AAC-LC configuration in `esds`. Support mono or stereo with an indexed or explicit sample rate.
- **Track policy** accepts video alone, audio alone or both, including multiple supported tracks of either kind. Report every track in `moov` child order, even if audio comes first. Reject the entire file for an unsupported track (including subtitles), encrypted content, external media references, multiple sample descriptions or fragments. Apply the same validation with either selector. Skip unknown ancillary boxes only within their validated bounds.

## JSON on success

Write one UTF-8 JSON object followed by a newline. Include only the requested top-level keys. `-show_format` selects the `format` object and `-show_streams` selects the `streams` array. Object member order and whitespace are immaterial. Array order and JSON types are significant.

All listed keys are required where applicable, except for the unknown durations described below. Omit inapplicable fields and all unlisted keys. Never substitute `null`, `"N/A"` or a zero for missing information.

| Location | Key | JSON type | Meaning |
| --- | --- | --- | --- |
| format | `filename` | string | Exact path argument, JSON-escaped, without canonicalization |
| format | `nb_streams` | integer | Number of tracks, even in format-only mode |
| format | `format_name` | string | Literal ffprobe demuxer name `mov,mp4,m4a,3gp,3g2,mj2` |
| format | `duration` | string | Movie duration in seconds |
| each stream | `index` | integer | Zero-based position in the track list |
| each stream | `id` | string | Original positive `tkhd` track ID in lowercase hexadecimal with `0x` prefix and no leading zeros |
| each stream | `codec_type`, `codec_name`, `codec_tag_string` | strings | Video uses `video`, `h264`, `avc1`. Audio uses `audio`, `aac`, `mp4a` |
| each stream | `profile` | string | Video profile as spelled above or `LC` for AAC |
| each stream | `time_base` | string | `1/N` with decimal media timescale N from `mdhd` |
| each stream | `duration_ts` | integer | Stream duration in media ticks |
| each stream | `duration` | string | Stream duration in seconds |
| video only | `width`, `height` | integers | Visible pixels after SPS cropping, before rotation or display scaling |
| video only | `level` | integer | H.264 `level_idc`, e.g. 31 for level 3.1 |
| audio only | `sample_rate` | string | Decimal samples per second, e.g. `"48000"` |
| audio only | `channels` | integer | 1 or 2 |

### Timing rules

Use exact rational arithmetic. Let M be the movie timescale and N the track's media timescale. Round to the nearest integer with ties up. Render seconds by rounding to integer microseconds, then printing exactly six fractional digits. For example, 1 tick at 90 kHz gives `"0.000011"`.

- **Movie** — Divide the `mvhd` duration by M.
- **Unedited track** — Use the `mdhd` duration directly as `duration_ts`.
- **Edited track** — Accept one normal-rate media edit, optionally preceded by an empty edit (`media_time = -1`). Convert the nonempty edit's segment duration D to media ticks by rounding `D × N / M`. The empty edit delays playback and contributes no media ticks. The media start offset selects the first sample, so do not subtract it from D. Reject other edit patterns as unsupported.
- **Stream seconds** — Divide `duration_ts` by N. An all-ones header duration at its declared width is unknown. Omit movie `duration` if unknown. If the stream duration source is unknown, omit both `duration_ts` and `duration`. A known zero remains zero.

These rules use declared metadata. ffprobe can infer or adjust timing from packets, particularly for reordered frames or imprecise edit lists. Compare timing exactly on fixtures whose declared and observed timelines agree. For discrepancies, keep the original ffprobe value and document the expected value from the headers for that fixture. Do not apply a global tolerance.

## Worked example

For `pair.mp4`, the movie lasts 1,000 ticks at 1 kHz. The video edit spans the entire second. The audio has 49,024 media ticks including 1,024 priming ticks. Its edit selects 1,000 movie ticks starting at media tick 1,024, so the reported audio duration is 48,000 ticks.

```json
{
  "streams": [
    {
      "index": 0,
      "id": "0x1",
      "codec_name": "h264",
      "codec_type": "video",
      "codec_tag_string": "avc1",
      "profile": "High",
      "level": 31,
      "width": 1280,
      "height": 720,
      "time_base": "1/90000",
      "duration_ts": 90000,
      "duration": "1.000000"
    },
    {
      "index": 1,
      "id": "0x2",
      "codec_name": "aac",
      "codec_type": "audio",
      "codec_tag_string": "mp4a",
      "profile": "LC",
      "sample_rate": "48000",
      "channels": 2,
      "time_base": "1/48000",
      "duration_ts": 48000,
      "duration": "1.000000"
    }
  ],
  "format": {
    "filename": "pair.mp4",
    "nb_streams": 2,
    "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
    "duration": "1.000000"
  }
}
```

For differential tests, project the reference output onto these keys. Compare each file with the same path argument to both tools. When comparing equivalent files under different names, compare `filename` to each supplied path separately. Keep stream order and compare IDs independently of indexes.

## Exit status and diagnostics

On a probe error, leave stdout empty and write one newline-terminated diagnostic to stderr starting with the exact prefix below, followed by a space and a short explanation. Escape newlines in paths. Report the first detected error. Successful probes leave stderr empty.

| Exit | Prefix | Examples |
| --- | --- | --- |
| 0 | — | Success or help |
| 2 | `rattleprobe: usage:` | Unknown option, missing selector, missing or extra path |
| 3 | `rattleprobe: io:` | Missing file, permission denied, system read or seek failure |
| 4 | `rattleprobe: malformed:` | Truncated box, missing required header, no tracks, zero timescale, duplicate or zero track ID, invalid codec record |
| 5 | `rattleprobe: unsupported:` | URL, stdin, non-seekable input, unsupported format, track, profile, edit or unrepresentable result |

A declared range extending past EOF is malformed. An operating system failure while reading an otherwise valid range is an I/O error. The exit codes and diagnostic prefixes are specific to rattleprobe.
