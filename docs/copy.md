# Copy MP4 streams

Use `rattleav` to put all or selected supported tracks in a new MP4 without decoding or re-encoding its samples. The [writer](writer.md) rebuilds the container and may drop ancillary metadata. The result can have different file bytes, sample addresses and interleaving. Keep the input stable until copying finishes.

## Run

After [building on x86-64 Linux](toolchain.md), try the [generated fixtures](../fixtures/README.md) from the repository root. Each output name must be unused.

```sh
python3 -B fixtures/generate.py --local
build/rattleav -i fixtures/generated/video-front.mp4 -c copy build/video.mp4
build/rattleav -i fixtures/generated/audio-end.mp4 -c copy build/audio.mp4
build/rattleav -i fixtures/generated/pair-end.mp4 -c copy build/both.mp4
build/rattleprobe -show_streams build/both.mp4
```

Use `-i INPUT -c copy OUTPUT` to copy all tracks in movie order. The CLI also accepts standalone `--help`, [AVC trimming](trim.md), [joining two clips](join.md), [HLS packaging](hls.md), [H.264 decoding](decode.md), [AAC extraction](extract.md) and [FLAC conversion](flac.md). Both paths must be local UTF-8 paths. Use `./-input.mp4` for a name starting with a dash. The runtime needs no FFmpeg installation. There is no overwrite flag or encoder.

## Select tracks

Read the zero-based `index` values in `rattleprobe -show_streams`. Put one
`-map 0:N` per desired stream after the input and before `-c copy`. The
first zero names the sole input. N is a decimal index in that file.
It differs from the permanent MP4 track ID, which stays with the track.
For the audio-first fixture, stream 0 is audio and stream 1 is video.

```sh
build/rattleprobe -show_streams fixtures/generated/audio-first.mp4
build/rattleav -i fixtures/generated/audio-first.mp4 -map 0:1 -c copy build/only-video.mp4
build/rattleav -i fixtures/generated/audio-first.mp4 -map 0:1 -map 0:0 -c copy build/video-first.mp4
```

Map order is output order. Selecting a subset updates the movie duration
to the longest retained track duration on the movie clock. An unknown
retained duration makes the new movie duration unknown. Each track keeps
its edit list, timestamps, sample bytes and codec configuration.

Selectors must be distinct, in range and explicit. Wildcards, stream
types and negative indices are unsupported. MP4 copy accepts multiple
maps. [Synchronized extraction](sync.md) requires two maps, video first.
Standalone video or audio decoding from MP4 requires one map.
All source track headers must parse, even
when selecting a subset. Codec and sample tables are checked only on
the requested tracks. An omitted audio or video track may therefore use
an unsupported codec, but a subtitle handler still rejects the file.

## Exit status

A successful copy is quiet. Help goes to stdout. An error prints one diagnostic to stderr and stops the entire copy. For track-specific errors the track number starts at one in source movie order, independent of its stored ID.

| Exit | Category | Examples |
| ---: | --- | --- |
| 0 | Success | Copy published or help printed |
| 2 | Usage | Invalid or repeated map, missing path, `-c libx264`, `-c:v copy` |
| 3 | I/O | Missing input, existing destination, unsupported staging filesystem, write or sync failure |
| 4 | Malformed | Truncated MP4, inconsistent sample counts, range outside media |
| 5 | Unsupported | URL, stdin, named pipe, unsupported codec, track or layout |

## Publication and interruption

The [command](../copy/main.rt) opens the input for reading and checks the complete plan before opening an output file. It stages the result in an unnamed Linux `O_TMPFILE` inode in the destination directory. It calls `fsync` on the file and then `linkat` to publish the complete result at the requested name. An existing file, hard link or symbolic link, including a broken link, blocks publication. If two writers race, only one can create the destination.

Use a filesystem that supports linking `O_TMPFILE` files. If the kernel denies direct linking via `AT_EMPTY_PATH`, the command retries through its own `/proc/self/fd` entry. If neither operation works the copy fails. Directory entries are not synced for crash durability. These filesystem and signal properties rely on Linux behavior outside the Rattle proofs.

To interrupt a large copy, press **Ctrl+C** in the foreground terminal. Before publication, termination closes the descriptor and the kernel discards the anonymous file. Once publication succeeds the complete file remains, even if the process stops before reporting success. The [CLI tests](../tests/stream_copy.py) send SIGTERM after observing the first write, force a write error with a file size limit, and exercise destination collisions.
