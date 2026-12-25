# Copy MP4 streams

Use `rattleav` to put every supported track in a new MP4 without decoding or re-encoding its samples. The [writer](writer.md) rebuilds the container and may drop ancillary metadata. The result can have different file bytes, sample addresses and interleaving. Keep the input stable until copying finishes.

## Run

After [building on x86-64 Linux](toolchain.md), try the [generated fixtures](../fixtures/README.md) from the repository root. Each output name must be unused.

```sh
python3 -B fixtures/generate.py --local
build/rattleav -i fixtures/generated/video-front.mp4 -c copy build/video.mp4
build/rattleav -i fixtures/generated/audio-end.mp4 -c copy build/audio.mp4
build/rattleav -i fixtures/generated/pair-end.mp4 -c copy build/both.mp4
build/rattleprobe -show_streams build/both.mp4
```

Use `-i INPUT -c copy OUTPUT` for MP4 stream copy. The CLI also accepts standalone `--help`, [HLS packaging](hls.md) and [FLAC conversion](flac.md). Both paths must be local UTF-8 paths. Use `./-input.mp4` for a name starting with a dash. The runtime needs no FFmpeg installation. There is no overwrite flag, per-track selection or encoder.

## Exit status

A successful copy is quiet. Help goes to stdout. An error prints one diagnostic to stderr and stops the entire copy. For track-specific errors the track number starts at one in movie order, independent of its stored ID.

| Exit | Category | Examples |
| ---: | --- | --- |
| 0 | Success | Copy published or help printed |
| 2 | Usage | Extra arguments, missing path, `-c libx264`, `-c:v copy` |
| 3 | I/O | Missing input, existing destination, unsupported staging filesystem, write or sync failure |
| 4 | Malformed | Truncated MP4, inconsistent sample counts, range outside media |
| 5 | Unsupported | URL, stdin, named pipe, unsupported codec, track or layout |

## Publication and interruption

The [command](../copy/main.rt) opens the input for reading and checks the complete plan before opening an output file. It stages the result in an unnamed Linux `O_TMPFILE` inode in the destination directory. It calls `fsync` on the file and then `linkat` to publish the complete result at the requested name. An existing file, hard link or symbolic link, including a broken link, blocks publication. If two writers race, only one can create the destination.

Use a filesystem that supports linking `O_TMPFILE` files. If the kernel denies direct linking via `AT_EMPTY_PATH`, the command retries through its own `/proc/self/fd` entry. If neither operation works the copy fails. Directory entries are not synced for crash durability. These filesystem and signal properties rely on Linux behavior outside the Rattle proofs.

To interrupt a large copy, press **Ctrl+C** in the foreground terminal. Before publication, termination closes the descriptor and the kernel discards the anonymous file. Once publication succeeds the complete file remains, even if the process stops before reporting success. The [CLI tests](../tests/stream_copy.py) send SIGTERM after observing the first write, force a write error with a file size limit, and exercise destination collisions.
