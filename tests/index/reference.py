"""Compare the byte iterator with physical packet locations from ffprobe."""
import json
import struct
import subprocess
import tempfile
from pathlib import Path

from cases import box, constant, offsets


def packets(path):
    # Include priming and other packets masked by edits. The byte index covers them all.
    cmd = ["ffprobe", "-v", "error", "-ignore_editlist", "1", "-show_entries",
           "stream=index,id:packet=stream_index,pos,size", "-of", "json", path]
    result = subprocess.run(cmd, capture_output=True, check=True, timeout=20)
    if result.stderr:
        raise AssertionError(f"{path.name}: {result.stderr!r}")
    data = json.loads(result.stdout)
    tracks = {s["index"]: int(s["id"], 16) for s in data["streams"]}
    by_track = {i: [] for i in tracks}
    for packet in data["packets"]:
        i = packet["stream_index"]
        by_track[i].append((tracks[i], int(packet["pos"]), int(packet["size"])))
    if not by_track or not all(by_track.values()):
        raise AssertionError(f"{path.name}: missing packets")
    return [entry for track in by_track.values() for entry in track]


def sparse_audio(source, path):
    # The generated audio-only file has one chunk with a variable-size stsz.
    # Repeat one complete AAC access unit, then switch to a constant stsz
    # and a co64 beyond 4 GiB. Preserve parent sizes by filling the slack.
    data = source.read_bytes()
    original = packets(source)
    _, pos, size = original[-2]
    frame = data[pos:pos + size]
    moov = data.index(b"moov") - 4
    begin = data.index(b"stsz", moov) - 4
    end = begin + struct.unpack_from(">I", data, begin)[0]
    if data[end:end + 16] != struct.pack(">I4sII", 20, b"stco", 0, 1):
        raise AssertionError("expected a single stco entry after stsz")
    end += 20
    address = 2**32 + 65536
    replacement = constant(size, len(original)) + offsets(address, wide=True)
    tail = box(b"free", bytes(end - begin - len(replacement) - 8))
    prefix = data[:data.index(b"mdat") - 4] + data[moov:begin] + replacement + tail + data[end:]
    with path.open("wb") as f:
        f.write(prefix)
        f.write(struct.pack(">I4sQ", 1, b"free", address - 8 - len(prefix)))
        f.seek(address - 8)
        f.write(box(b"mdat", frame * len(original)))
    expected = [(track, address + i * size, size) for i, (track, _, _) in enumerate(original)]
    if packets(path) != expected:
        raise AssertionError("ffprobe did not see the intended constant-size 64-bit layout")


def compare(exe, folder):
    total = 0
    with tempfile.TemporaryDirectory() as tmp:
        wide = Path(tmp) / "sparse-audio.mp4"
        sparse_audio(folder / "audio-end.mp4", wide)
        files = [folder / f"{kind}-{order}.mp4" for kind in ("pair", "audio", "video")
                 for order in ("front", "end")] + [folder / "audio-first.mp4", wide]
        for path in files:
            expected = packets(path)
            if path.name.startswith("pair-"):
                physical = [track for track, _, _ in sorted(expected, key=lambda row: row[1])]
                if (len(set(physical)) != 2 or len({size for _, _, size in expected}) < 2 or
                        sum(a != b for a, b in zip(physical, physical[1:])) < 3):
                    raise AssertionError("expected interleaved variable-size packets")
            run = subprocess.run([exe, path], capture_output=True, text=True, check=True, timeout=15)
            actual = [tuple(map(int, row.split())) for row in run.stdout.splitlines()]
            if run.stderr or len(expected) != len(actual):
                raise AssertionError(f"{path.name}: expected {len(expected)} samples, "
                                     f"got {len(actual)}, stderr {run.stderr!r}")
            for i, (want, got) in enumerate(zip(expected, actual)):
                if want != got:
                    raise AssertionError(f"{path.name} sample {i}: expected {want}, got {got}")
            total += len(actual)
    print(f"{total} sample IDs, positions and sizes matched ffprobe across {len(files)} files.")
