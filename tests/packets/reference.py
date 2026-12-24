"""Compare decoded sample tables with live ffprobe packet timestamps in track ticks."""
from itertools import zip_longest
import json
from pathlib import Path
import subprocess
import tempfile


# At 25 fps these 90 kHz tracks have 3,600 ticks per frame. 0.64 s spans
# exactly 16 frames and 30 AAC blocks, plus one 1,024-sample priming block.
CASES = {
    "reordered.mp4": [
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "0.64",
        "-map", "0:v", "-map", "1:a", "-bf", "2", "-c:a", "aac", "-profile:a", "aac_low",
        "-streamid", "0:3", "-streamid", "1:11", "-use_stream_ids_as_track_ids", "1",
    ],
    "variable.mp4": [
        "-frames:v", "16", "-bf", "0", "-vf", "select='mod(n+1,4)'", "-fps_mode", "vfr",
    ],
    "signed.mp4": ["-frames:v", "16", "-bf", "2", "-movflags", "+negative_cts_offsets"],
}


def encode(path):
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=96x64:r=25",
        *CASES[path.name], "-c:v", "libx264", "-threads:v", "1", "-pix_fmt", "yuv420p",
        "-g", "8", "-x264-params", "b-adapt=0:scenecut=0", "-video_track_timescale", "90000",
        path,
    ], check=True, timeout=30)


def reference(path):
    data = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=index,id,codec_name:packet=stream_index,dts,pts,duration,flags,pos,size",
        "-of", "json", path,
    ], timeout=15))
    pair = path.name == "reordered.mp4"
    layout = [(s["index"], int(s["id"], 16), s["codec_name"]) for s in data["streams"]]
    if layout != ([(0, 3, "h264"), (1, 11, "aac")] if pair else [(0, 1, "h264")]):
        raise ValueError(f"{path.name}: unexpected tracks {layout}")

    # Regroup interleaved packets in movie order without sorting by presentation time.
    tracks = [[] for _ in layout]
    for packet in data["packets"]:
        idx = packet["stream_index"]
        tracks[idx].append((layout[idx][1], packet["dts"], packet["pts"],
                            packet["duration"], int("K" in packet["flags"]),
                            int(packet["pos"]), int(packet["size"])))

    video = tracks[0]
    if len(video) != 16 or {row[4] for row in video} != {0, 1}:
        raise ValueError(f"{path.name}: expected 16 video samples with mixed sync flags")
    if path.name == "variable.mp4":
        if {row[3] for row in video} != {3600, 7200}:
            raise ValueError("variable.mp4: expected both single and double frame durations")
    elif not any(a[2] > b[2] for a, b in zip(video, video[1:])):
        raise ValueError(f"{path.name}: presentation timestamps must reorder")

    if pair:
        audio = tracks[1]
        if len(audio) != 31 or audio[0][:5] != (11, -1024, -1024, 1024, 1):
            raise ValueError("reordered.mp4: missing AAC priming or unexpected packet count")
        if video[0][1:3] != (-7200, 0):
            raise ValueError("reordered.mp4: expected a two-frame decode lead")
    if path.name == "signed.mp4":
        # The muxer writes ctts v1, with minimum offset -3,600 and no edit shift.
        # ffprobe advances the DTS origin by one frame to keep DTS <= PTS.
        # Undo only this known shift. Never infer an offset from driver output.
        if video[0][1:3] != (-3600, 0):
            raise ValueError("signed.mp4: unexpected ffprobe timestamp origin")
        tracks[0] = [(tid, dts + 3600, pts, dur, key, pos, size)
                     for tid, dts, pts, dur, key, pos, size in video]
        if min(row[2] - row[1] for row in tracks[0]) != -3600:
            raise ValueError("signed.mp4: expected a negative one-frame composition offset")

    return [row for track in tracks for row in track]


def compare(binary, path):
    expected = reference(path)
    output = subprocess.check_output([binary, path], text=True, timeout=15)
    actual = [tuple(map(int, line.split())) for line in output.splitlines()]
    for i, (want, got) in enumerate(zip_longest(expected, actual), 1):
        if want != got:
            raise ValueError(f"{path.name}: row {i} (track, DTS, PTS, duration, sync, pos, size) "
                             f"expected {want}, actual {got}")
    print(f"{path.name}: checked {len(expected)} packet times, durations, flags and byte ranges")


def generated(binary):
    with tempfile.TemporaryDirectory() as tmp:
        for name in CASES:
            path = Path(tmp) / name
            encode(path)
            compare(binary, path)
