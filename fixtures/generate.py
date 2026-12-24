"""Build and check the tiny MP4 corpus for rattleprobe v0.1."""

import argparse
import difflib
import json
from pathlib import Path
import shlex
import struct
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
MEDIA = ROOT / "generated"
SNAPSHOT = ROOT / "expected.json"
BUILD = "7.1.6-0+deb13u1"

# Map order is also the expected track order.
CASES = {
    "audio-front.mp4": (["audio"], "front"),
    "audio-end.mp4": (["audio"], "end"),
    "video-front.mp4": (["video"], "front"),
    "video-end.mp4": (["video"], "end"),
    "audio-first.mp4": (["audio", "video"], "front"),
    "pair-front.mp4": (["video", "audio"], "front"),
    "pair-end.mp4": (["video", "audio"], "end"),
    "fragmented.mp4": (["video"], "fragmented"),
}
SOURCES = {
    "video": "color=c=black:s=160x90:r=25",
    "audio": "anullsrc=r=48000:cl=stereo",
}
ENTRIES = (
    "format=filename,nb_streams,format_name,duration:"
    "stream=index,id,codec_type,codec_name,codec_tag_string,profile,time_base,"
    "duration_ts,duration,width,height,level,sample_rate,channels"
)


def run(*args):
    print(shlex.join(args), flush=True)
    return subprocess.check_output(args, cwd=MEDIA, text=True)


def encode(name, tracks, layout):
    args = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    for track in tracks:
        args.extend(["-f", "lavfi", "-i", SOURCES[track]])
    for index in range(len(tracks)):
        args.extend(["-map", str(index)])
    args.extend(["-t", "1"])
    if "video" in tracks:
        args.extend([
            "-c:v", "libx264", "-profile:v", "high", "-threads:v", "1",
            "-pix_fmt", "yuv420p", "-bf", "0", "-video_track_timescale", "90000",
        ])
    if "audio" in tracks:
        args.extend(["-c:a", "aac", "-profile:a", "aac_low"])
    if layout == "front":
        args.extend(["-movflags", "+faststart"])
    if layout == "fragmented":
        args.extend(["-movflags", "+empty_moov+frag_keyframe+default_base_moof"])
    run(*args, name)


def boxes(name):
    """Read the ordinary 32-bit top-level boxes used by these tiny fixtures."""
    data = (MEDIA / name).read_bytes()
    offset = 0
    result = {}
    while offset < len(data):
        if len(data) - offset < 8:
            sys.exit(f"{name}: incomplete box header at {offset}")
        size, tag = struct.unpack_from(">I4s", data, offset)
        if size < 8 or size > len(data) - offset or tag in result:
            sys.exit(f"{name}: unexpected {tag!r} box at {offset}")
        result[tag] = offset
        offset += size
    return result


def inspect(name, tracks, layout):
    offsets = boxes(name)
    if not {b"ftyp", b"moov", b"mdat"} <= offsets.keys():
        sys.exit(f"{name}: missing required top-level box")
    if (offsets[b"moov"] < offsets[b"mdat"]) != (layout != "end"):
        sys.exit(f"{name}: wrong moov placement")
    if (b"moof" in offsets) != (layout == "fragmented"):
        sys.exit(f"{name}: unexpected fragmentation state")

    info = json.loads(run("ffprobe", "-v", "error", "-show_entries", ENTRIES,
                          "-of", "json", name))
    streams = info["streams"]
    if [s["codec_type"] for s in streams] != tracks:
        sys.exit(f"{name}: wrong track order or count")
    if layout == "fragmented":
        return {"exit": 5, "stderr_prefix": "rattleprobe: unsupported:"}
    return {"exit": 0, "stdout": {"format": info["format"], "streams": streams}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="inspect existing media only")
    modes.add_argument("--update", action="store_true",
                       help="regenerate media and rewrite expected.json")
    modes.add_argument("--local", action="store_true",
                       help="generate and compare with the local build, keeping the pinned snapshot")
    args = parser.parse_args()
    MEDIA.mkdir(exist_ok=True)
    for tool in ("ffmpeg", "ffprobe"):
        version = run(tool, "-version").splitlines()[0].split()[2]
        if version != BUILD:
            message = f"{tool}: expected {BUILD}, got {version}"
            if not args.local:
                sys.exit(f"{message}. See fixtures/README.md")
            print(f"Local comparison only. {message}", file=sys.stderr)

    expected = {}
    for name, (tracks, layout) in CASES.items():
        if not args.check:
            encode(name, tracks, layout)
        expected[name] = inspect(name, tracks, layout)

    for kind in ("audio", "video", "pair"):
        front = expected[f"{kind}-front.mp4"]["stdout"]
        back = expected[f"{kind}-end.mp4"]["stdout"]
        if front["streams"] != back["streams"] or front["format"] != {
            **back["format"], "filename": f"{kind}-front.mp4"
        }:
            sys.exit(f"{kind}: changing moov placement changed metadata")

    # Preserve the original moov header but remove its entire payload.
    end = boxes("pair-end.mp4")[b"moov"] + 8
    prefix = (MEDIA / "pair-end.mp4").read_bytes()[:end]
    truncated = MEDIA / "truncated.mp4"
    if not args.check:
        truncated.write_bytes(prefix)
    if truncated.read_bytes() != prefix or int.from_bytes(prefix[-8:-4], "big") <= 8:
        sys.exit("truncated.mp4: expected a moov box extending past EOF")
    expected[truncated.name] = {"exit": 4, "stderr_prefix": "rattleprobe: malformed:"}

    snapshot = {"reference_build": BUILD, "cases": expected}
    actual = json.dumps(snapshot, indent=2, sort_keys=True) + "\n"
    if args.update:
        SNAPSHOT.write_text(actual, encoding="utf-8")
        print(f"Updated {SNAPSHOT.name}. Review the diff before committing.")
    else:
        saved = SNAPSHOT.read_text(encoding="utf-8")
        if saved != actual:
            diff = difflib.unified_diff(saved.splitlines(True), actual.splitlines(True),
                                        fromfile=SNAPSHOT.name, tofile="observed")
            sys.exit("".join(diff))
        print(f"Checked {len(expected)} MP4 fixtures.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
