"""Check both packet views after a real stream copy, with negative controls."""
import copy
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fixtures"))
from roundtrip import compare, tracks, verify
from packets.reference import CASES, encode


class Comparator(unittest.TestCase):
    def setUp(self):
        self.data = {
            "streams": [dict(index=0, id="0x11", codec_name="aac", codec_type="audio",
                             time_base="1/48000", extradata_hash="SHA256:" + "f" * 64)],
            "packets": [dict(stream_index=0, size="3", flags="K__", dts=i * 1024,
                             pts=i * 1024, duration=1024, data_hash="SHA256:" + str(i+1) * 64)
                        for i in (-1, 0, 1)],
        }
        self.expected = tracks(self.data)

    def test_equivalent_clock_and_one_tick_error(self):
        stream = self.data["streams"][0]
        stream["time_base"] = "1/96000"
        for row in self.data["packets"]:
            for field in ("dts", "pts", "duration"):
                row[field] *= 2
        compare(self.expected, tracks(self.data))
        self.data["packets"][1]["pts"] += 1
        with self.assertRaisesRegex(ValueError, "packet 1 pts.*1/96000"):
            compare(self.expected, tracks(self.data))

    def test_preservation_fields(self):
        for key, change in (("data_hash", "SHA256:" + "b" * 64), ("flags", "___"),
                            ("dts", 7), ("duration", 1), ("size", "1")):
            other = copy.deepcopy(self.data)
            other["packets"][0][key] = change
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "packet 0"):
                compare(self.expected, tracks(other))
        self.data["streams"][0]["id"] = "0x7"
        with self.assertRaisesRegex(ValueError, "track 17 id"):
            compare(self.expected, tracks(self.data))


def corruptions(data):
    # The canonical single-video output has one stco and stsz, one sample
    # per chunk and a single stts run. Change only the indicated table words.
    moov = data.rindex(b"moov")
    co, sz, ts = (data.index(tag, moov) for tag in (b"stco", b"stsz", b"stts"))
    n, = struct.unpack_from(">I", data, co + 8)
    if n < 3 or struct.unpack_from(">II", data, ts + 8) != (1, n):
        raise AssertionError("expected one constant-duration run with at least three frames")

    missing = bytearray(data)
    for field in (co + 8, sz + 12, ts + 12):
        struct.pack_into(">I", missing, field, n - 1)
    yield "missing", missing, "packet count"

    duplicate = bytearray(data)
    # Give sample 2 the exact location and size of sample 1. The count stays the same.
    for field in (co + 12, sz + 16):
        duplicate[field + 4:field + 8] = data[field:field + 4]
    yield "duplicate", duplicate, "packet 1 payload"

    shifted = bytearray(data)
    duration, = struct.unpack_from(">I", data, ts + 16)
    struct.pack_into(">I", shifted, ts + 16, duration + 1)
    yield "shifted", shifted, "packet 0 duration"


class RoundTrip(unittest.TestCase):
    def test_file_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [self.fixtures / name for name in (
                "audio-end.mp4", "audio-front.mp4", "video-end.mp4", "video-front.mp4",
                "pair-front.mp4", "pair-end.mp4", "audio-first.mp4")]
            for name in CASES:
                encode(root / name)
                files.append(root / name)
            four = root / "four.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", files[4],
                            "-map", "0:a", "-map", "0:v", "-map", "0:v", "-map", "0:a",
                            "-c", "copy", "-use_stream_ids_as_track_ids", "1",
                            "-streamid", "0:29", "-streamid", "1:7", "-streamid", "2:320",
                            "-streamid", "3:1", four], check=True, timeout=20)
            files.append(four)
            total = 0
            for source in files:
                with self.subTest(source=source.name):
                    dest = root / ("out-" + source.name)
                    subprocess.run([self.binary, "-i", source, "-c", "copy", dest],
                                   check=True, timeout=20)
                    stored, edited = verify(source, dest)
                    self.assertGreater(min(stored, edited), 0)
                    total += stored
            print(f"Compared {len(files)} stream copies with {total} stored packets.")
            source = self.fixtures / "video-end.mp4"
            for name, content, reason in corruptions((root / "out-video-end.mp4").read_bytes()):
                bad = root / (name + ".mp4")
                bad.write_bytes(content)
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, reason):
                    verify(source, bad)

            # Shift a real composition timestamp without changing durations or bytes.
            shifted = bytearray((root / "out-reordered.mp4").read_bytes())
            offset = shifted.index(b"ctts", shifted.rindex(b"moov")) + 16
            delta, = struct.unpack_from(">I", shifted, offset)
            struct.pack_into(">I", shifted, offset, delta + 1)
            bad = root / "shifted-pts.mp4"
            bad.write_bytes(shifted)
            with self.assertRaisesRegex(ValueError, "packet 0 pts"):
                verify(root / "reordered.mp4", bad)


if __name__ == "__main__":
    RoundTrip.binary = Path(sys.argv.pop(1)).resolve()
    RoundTrip.fixtures = Path(sys.argv.pop(1)).resolve()
    unittest.main()
