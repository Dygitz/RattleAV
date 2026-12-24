# MP4 fixtures for rattleprobe v0.1

Run from the repository root with Python 3.9+ and FFmpeg with the libx264 and AAC encoders. No Python packages or input media are required.

```sh
python3 fixtures/generate.py
```

This command creates or overwrites the nine MP4s in the ignored `fixtures/generated/` directory, then checks them against [expected.json](expected.json). Together they occupy about 21 KB. Each FFmpeg and ffprobe command is printed as it runs. To replay one, run it from `fixtures/generated/`.

## Reference build

The snapshots use **ffmpeg and ffprobe 7.1.6-0+deb13u1** on Debian 13 amd64. The generator checks both version strings. On a fresh Debian 13 system with security updates enabled, install the [Debian package](https://packages.debian.org/trixie/ffmpeg) as root.

```sh
apt-get update
apt-get install -y python3 'ffmpeg=7:7.1.6-0+deb13u1'
```

If the package has been superseded, the [Debian snapshot archive](https://snapshot.debian.org/package/ffmpeg/7%3A7.1.6-0%2Bdeb13u1/) lists the pinned build. For a quick comparison on another build, run `python3 fixtures/generate.py --local`. It reports version mismatches and still requires the same metadata. Only the pinned build can refresh the snapshot.

## Cases

All complete files last one second. Video is a black 160×90 frame repeated at 25 fps, encoded as H.264 High 4:2:0 with no B-frames. Audio is stereo digital silence encoded as AAC-LC at 48 kHz. FFmpeg writes the movie after the media by default. The front variants use `-movflags +faststart`.

| File | Tracks in order | Layout | Expected rattleprobe exit |
| --- | --- | --- | --- |
| `audio-front.mp4` | AAC | `moov` before `mdat` | 0 |
| `audio-end.mp4` | AAC | `moov` after `mdat` | 0 |
| `video-front.mp4` | H.264 | `moov` before `mdat` | 0 |
| `video-end.mp4` | H.264 | `moov` after `mdat` | 0 |
| `pair-front.mp4` | H.264, AAC | `moov` before `mdat` | 0 |
| `pair-end.mp4` | H.264, AAC | `moov` after `mdat` | 0 |
| `audio-first.mp4` | AAC, H.264 | `moov` before `mdat` | 0 |
| `fragmented.mp4` | H.264 | Empty initial movie tables and a `moof` | 5, unsupported |
| `truncated.mp4` | Source has H.264, AAC | `pair-end.mp4` cut immediately after the eight-byte `moov` header | 4, malformed |

For the seven successful cases, each `stdout` object contains the [v0.1 fields](../docs/rattleprobe-v0.1.md) selected from ffprobe JSON. The generator passes only the basename so that paths are portable. Use that same argument when comparing a probe from `fixtures/generated/`. The two-track examples have 90,000 video ticks and 48,000 audio ticks after the audio edit skips 1,024 priming samples.

The generator checks box bounds and placement, track order, identical metadata apart from filenames across each front/end pair, the presence of a fragment and the exact truncation point. The error exits and stderr prefixes come from the v0.1 contract. ffprobe can read the fragmented file and may report an empty track list for the truncated file.

## Compare a built rattleprobe with ffprobe

After generating the fixtures and [building the CLI](../docs/toolchain.md), run these commands from the repository root.

```sh
python3 -B fixtures/test_compare.py
python3 -B fixtures/compare.py build/rattleprobe
```

The [CI workflow](../.github/workflows/verify.yml) runs the self-tests, installs Ubuntu’s FFmpeg package for reference checks, then runs `python3 fixtures/generate.py --local` and compares the same verified binary against live ffprobe. A version difference is reported and all reference fields must still match the pinned snapshot. CI never refreshes that snapshot.

The self-tests need only Python. They deliberately change an expected duration by one tick and check that the report identifies the stream, key and both values. They also cover missing or extra fields, stream order, JSON types, selector behavior and diagnostics.

The comparison runs ffprobe once per file, then runs rattleprobe with both selectors, format only and streams only. Both tools receive the same basename in the same directory. The checker uses `-show_entries` to select the v0.1 fields and ignores unrelated ffprobe sections such as `programs`. It checks the seven successful reference results against the pinned snapshots and compares the selected rattleprobe output directly with the live reference.

Object key order and whitespace are immaterial. The checker preserves array order and compares every key, type and value, including IDs and exact durations. The seven supported fixtures need no timing exceptions. Each mismatch goes to stderr with the filename, selector and JSON path. For example, a one-tick regression would produce

```text
pair-front.mp4: -show_streams $.streams[1].duration_ts: expected 48000, actual 48001
```

For the two negative fixtures the checker applies the contract to all three selector combinations. It requires the expected exit code, empty stdout and a single newline-terminated diagnostic with the right prefix. A failed comparison exits nonzero. Neither comparison command changes the files or snapshots. FFmpeg and ffprobe are test dependencies only.

## When movie and stream durations differ

For very short audio files, the movie header can declare a different duration from the one ffprobe reports. To reproduce this outside the nine-file corpus, run the following commands with the reference build in a directory where `short.mp4` does not exist.

```sh
ffmpeg -v error -nostdin -f lavfi -i anullsrc=r=44100:cl=mono -frames:a 2 -c:a aac -profile:a aac_low short.mp4
ffprobe -v error -show_entries format=duration:stream=duration -of json short.mp4
build/rattleprobe -show_format -show_streams short.mp4
```

Both tools give the stream duration as `0.046009`. The movie header declares 47 ticks at 1,000 ticks per second. The [v0.1 timing rules](../docs/rattleprobe-v0.1.md#timing-rules) therefore give `0.047000` for `format.duration`. The reference reports `0.046009` for that field.

These are the observed differences for two-frame AAC-LC encodes with the same command, varying the sample rate and using either mono or stereo. Values are in seconds. The comparator reports these differences without applying a tolerance.

| Sample rate (Hz) | Movie header and rattleprobe | ffprobe |
| ---: | ---: | ---: |
| 7350 | 0.279000 | 0.277959 |
| 11025 | 0.186000 | 0.186032 |
| 12000 | 0.171000 | 0.170000 |
| 22050 | 0.093000 | 0.093016 |
| 24000 | 0.086000 | 0.085000 |
| 44100 | 0.047000 | 0.046009 |
| 48000 | 0.043000 | 0.042000 |
| 88200 | 0.024000 | 0.023005 |
| 96000 | 0.022000 | 0.021000 |

## Recheck and update

- Run `python3 fixtures/generate.py --check` to check existing MP4s without replacing them.
- Run `python3 fixtures/test_generate.py` to generate a clean temporary set and exercise incorrect layout, missing fragmentation, missing truncation and snapshot drift.
- After an intentional fixture or reference change, run `python3 fixtures/generate.py --update`, review `git diff -- fixtures/expected.json`, then rerun the default command. Commit the script and updated expectations together. Keep generated media local.
