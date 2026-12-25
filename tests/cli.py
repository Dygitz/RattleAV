"""Run the real CLI with an empty PATH. All inputs are synthetic MP4 headers."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

# The AAC suite already links both shared MP4 builders.
sys.path.insert(0, str(Path(__file__).resolve().parent / "aac"))
from movie_cases import box, movie, track
from sample_cases import entry, media
from aac.check import asc, record as esds
from avc.check import sequence, record as avcc


FORMAT = "-show_format"
STREAMS = "-show_streams"
BOTH = (FORMAT, STREAMS)
AUDIO = media(entry(b"mp4a", box(b"esds", esds(asc()))))
VIDEO = media(entry(b"avc1", box(b"avcC", avcc(sequence(crop=(0, 0, 0, 3))))))
UNKNOWN = 2**32 - 1
PAIR = movie(track(53, b"soun", minf=AUDIO, scale=44100, duration=44100),
             track(12, minf=VIDEO))
NAME = 'café "clip" \\ \t\n\r\b\f\x01 🐍.mp4'


class CommandLine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        (cls.root / NAME).write_bytes(PAIR)
        (cls.root / "-clip.mp4").write_bytes(PAIR)

    def invoke(self, *args):
        return subprocess.run([self.binary, *args], cwd=self.root, env={"PATH": ""},
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=5)

    def success(self, *args):
        result = self.invoke(*args)
        self.assertEqual((result.returncode, result.stderr), (0, b""), result)
        self.assertTrue(result.stdout.endswith(b"\n"))
        self.assertEqual(result.stdout.count(b"\n"), 1)
        return result.stdout

    def reject(self, code, *args):
        prefix = {2: "usage", 3: "io", 4: "malformed", 5: "unsupported"}[code]
        result = self.invoke(*args)
        self.assertEqual((result.returncode, result.stdout), (code, b""), result)
        message = result.stderr.decode("utf-8")
        self.assertRegex(message, rf"^rattleprobe: {prefix}: [^\r\n]+\n\Z")

    def test_help(self):
        result = self.invoke("--help")
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        for option in ("rattleprobe", FORMAT, STREAMS, "-v", "-of"):
            self.assertIn(option, result.stdout.decode())

    def test_selectors_escaping_order_and_types(self):
        output = self.success(STREAMS, "-of", "json", FORMAT, "-v", "error", NAME)
        self.assertEqual(output, self.success(*BOTH, NAME))
        data = json.loads(output)
        self.assertEqual(data, {
            "format": {"filename": NAME, "nb_streams": 2, "duration": "1.000000",
                       "format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
            "streams": [
                {"index": 0, "id": "0x35", "codec_type": "audio", "codec_name": "aac",
                 "codec_tag_string": "mp4a", "profile": "LC", "sample_rate": "44100",
                 "channels": 1, "time_base": "1/44100", "duration_ts": 44100,
                 "duration": "1.000000"},
                {"index": 1, "id": "0xc", "codec_type": "video", "codec_name": "h264",
                 "codec_tag_string": "avc1", "profile": "Baseline", "width": 160,
                 "height": 90, "level": 31, "time_base": "1/90000", "duration_ts": 90000,
                 "duration": "1.000000"},
            ],
        })
        for key in ("format", "streams"):
            self.assertEqual(json.loads(self.success("-show_" + key, NAME)), {key: data[key]})

    def test_mp4_size_collides_with_ebml_signature(self):
        # The first word is both a legal MP4 size and the WebM header ID.
        with (self.root / "large.mp4").open("wb") as file:
            file.write(bytes.fromhex("1a45dfa3") + b"mdat")
            file.seek(0x1A45DFA3)
            file.write(PAIR)
        streams = json.loads(self.success(STREAMS, "large.mp4"))["streams"]
        self.assertEqual([s["codec_name"] for s in streams], ["aac", "h264"])

    def test_literal_path(self):
        for args in [(FORMAT, "--", "-clip.mp4"), (FORMAT, "./-clip.mp4")]:
            self.assertEqual(json.loads(self.success(*args))["format"]["filename"], args[-1])

    def test_unknowns_and_zero(self):
        data = movie(track(1, minf=VIDEO, duration=UNKNOWN),
                     track(0xCAFE, minf=VIDEO, duration=0), duration=UNKNOWN)
        (self.root / "unknown.mp4").write_bytes(data)
        result = json.loads(self.success(*BOTH, "unknown.mp4"))
        self.assertNotIn("duration", result["format"])
        unknown, zero = result["streams"]
        self.assertNotIn("duration", unknown)
        self.assertNotIn("duration_ts", unknown)
        self.assertEqual(unknown["time_base"], "1/90000")
        self.assertEqual((zero["duration_ts"], zero["duration"], zero["id"]),
                         (0, "0.000000", "0xcafe"))

    def test_bad_arguments(self):
        for args in [(), (NAME,), (FORMAT,), ("--help", NAME), (FORMAT, NAME, NAME),
                     (FORMAT, NAME, STREAMS), (FORMAT, "--"), (FORMAT, "-bad", NAME),
                     (FORMAT, "-v", "warning", NAME), (FORMAT, "-of", "xml", NAME),
                     (FORMAT, "-v"), (FORMAT, "-of"), (STREAMS, STREAMS, NAME),
                     (FORMAT, FORMAT, NAME), (FORMAT, "-of", "json", "-of", "json", NAME),
                     (FORMAT, "-v", "error", "-v", "error", NAME)]:
            with self.subTest(args=args):
                self.reject(2, *args)

    def test_file_errors(self):
        self.reject(2, FORMAT, b"bad\xff.mp4")
        self.reject(3, FORMAT, "no\nsuch\rfile")
        self.reject(5, STREAMS, "-")
        self.reject(5, FORMAT, "https://example.invalid/clip.mp4")
        os.mkfifo(self.root / "pipe")
        self.reject(5, FORMAT, "pipe")
        for code, blob in [(4, PAIR[:-1]), (4, PAIR[:10]), (5, b"RIFF1234WAVE"),
                           (5, PAIR + box(b"moof"))]:
            with self.subTest(code=code, length=len(blob)):
                (self.root / "input").write_bytes(blob)
                self.reject(code, *BOTH, "input")

    def test_invalid_second_track_never_leaks_partial_output(self):
        first = track(2, minf=VIDEO)
        for code, config in [(4, b"\x12"), (5, esds(asc(channels=6)))]:
            second = track(3, b"soun", minf=media(entry(b"mp4a", box(b"esds", config))))
            (self.root / "bad-track.mp4").write_bytes(movie(first, second))
            for flags in [(FORMAT,), (STREAMS,), BOTH]:
                with self.subTest(flags=flags, code=code):
                    self.reject(code, *flags, "bad-track.mp4")


if __name__ == "__main__":
    CommandLine.binary = Path(sys.argv.pop(1)).resolve()
    unittest.main()
