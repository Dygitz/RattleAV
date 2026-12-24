"""Compare compressed MP4 tracks with ffprobe, independently of RattleAV."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess
import sys


FIELDS = ("stream=index,id,codec_type,codec_name,time_base,extradata_hash:"
          "packet=stream_index,size,flags,dts,pts,duration,data_hash:"
          "packet_side_data=side_data_type,skip_samples,discard_padding")


def digest(value):
    if not re.fullmatch(r"SHA256:[0-9a-f]{64}", value):
        raise ValueError(f"expected a SHA-256 digest, got {value!r}")
    return value


def tracks(data):
    """Keep movie order and each stream's decode order. Never sort by timestamp."""
    result = []
    clocks = {}
    ids = set()
    for stream in data["streams"]:
        index = stream["index"]
        ident = int(stream["id"], 16)
        scale = Fraction(stream["time_base"])
        if index != len(result) or ident <= 0 or ident in ids or scale <= 0:
            raise ValueError(f"invalid stream identity or clock at stream {index}")
        ids.add(ident)
        clocks[index] = scale
        result.append(dict(id=ident, kind=stream["codec_type"], codec=stream["codec_name"],
                           config=digest(stream["extradata_hash"]), packets=[]))
    if not result:
        raise ValueError("expected at least one track")
    for row in data["packets"]:
        index = row["stream_index"]
        clock = clocks[index]
        sample = dict(payload=digest(row["data_hash"]), size=int(row["size"]),
                      flags=row["flags"], side_data=row.get("side_data_list", []))
        for key in ("dts", "pts", "duration"):
            sample[key] = int(row[key]) * clock
        result[index]["packets"].append(sample)
    return result


def probe(path, raw):
    command = ["ffprobe", "-v", "error", "-ignore_editlist", str(int(raw)),
               "-show_data_hash", "sha256", "-show_entries", FIELDS, "-of", "json",
               path.resolve()]
    run = subprocess.run(command, capture_output=True, timeout=60)
    if run.returncode or run.stderr:
        raise ValueError(f"{path}: ffprobe exited {run.returncode}, stderr {run.stderr!r}")
    return tracks(json.loads(run.stdout))


def same(where, expected, actual):
    if expected != actual:
        raise ValueError(f"{where}: expected {expected}, got {actual}")


def compare(before, after):
    same("track count", len(before), len(after))
    for i, (left, right) in enumerate(zip(before, after)):
        where = f"stream {i}, track {left['id']}"
        for key in ("id", "kind", "codec", "config"):
            same(f"{where} {key}", left[key], right[key])
        a, b = left["packets"], right["packets"]
        same(f"{where} packet count", len(a), len(b))
        for j, (source, target) in enumerate(zip(a, b)):
            for key, value in source.items():
                same(f"{where} packet {j} {key}", value, target[key])


def verify(source, destination):
    # Edits can hide preroll or tail packets. Compare both the full stored
    # sequence and ffprobe's edited playback view.
    counts = []
    for raw in (True, False):
        try:
            before = probe(source, raw)
            compare(before, probe(destination, raw))
        except (KeyError, ValueError, ZeroDivisionError) as exc:
            mode = "stored" if raw else "edited"
            raise ValueError(f"{source.name} -> {destination.name} ({mode}): {exc}") from exc
        counts.append(sum(len(t["packets"]) for t in before))
    return tuple(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        stored, edited = verify(args.source, args.destination)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
    print(f"Matched {stored} stored and {edited} edited packets.")
