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

The generator checks box bounds and placement, track order, identical metadata apart from filenames across each front/end pair, the presence of a fragment and the exact truncation point. The error exits and stderr prefixes come from the v0.1 contract. ffprobe can read the fragmented file. These checks run independently of the future rattleprobe executable.

## Recheck and update

- Run `python3 fixtures/generate.py --check` to check existing MP4s without replacing them.
- Run `python3 fixtures/test_generate.py` to generate a clean temporary set and exercise incorrect layout, missing fragmentation, missing truncation and snapshot drift.
- After an intentional fixture or reference change, run `python3 fixtures/generate.py --update`, review `git diff -- fixtures/expected.json`, then rerun the default command. Commit the script and updated expectations together. Keep generated media local.
