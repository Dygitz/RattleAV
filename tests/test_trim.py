"""Exact stream-copy cuts, with optional independent packet and decoder checks."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from test_hls import IDR, P, frames, nal, packets
from writer.inputs import (LOCAL, avcc, box, entry, mapping, offsets, pair, rows,
                           sequence, sizes, table)
from movie.check import timed, track


SAMPLES = (IDR, P, nal(b"\x09\xf0") + IDR, P, IDR, P)
DELTAS = (100, 200, 300, 100, 200, 100)


def source(version=0, rate=1000, sync=(1, 3, 5), extra=b"", edits=b"",
           deltas=DELTAS, media=None):
    """Nonuniform sample lengths and durations, with 64-bit source offsets."""
    if media is None:
        media = sum(deltas)
    positions = [8 + len(b"".join(SAMPLES[:i])) for i in range(len(SAMPLES))]
    desc = table(b"stsd", entry(b"avc1", box(b"avcC", avcc(sequence()))))
    times = rows(b"stts", [(1, d) for d in deltas], "II")
    keys = rows(b"stss", [(s,) for s in sync], "I")
    lengths = sizes(*(len(s) for s in SAMPLES))
    stbl = box(b"stbl", desc + times + keys + mapping((1, 1, 1)) + lengths +
               offsets(*positions, wide=True) + extra)
    dref = box(b"dinf", table(b"dref", LOCAL))
    vmhd = box(b"vmhd", struct.pack(">I", 1) + bytes(8))
    info = box(b"minf", vmhd + dref + stbl)
    movie_ticks = (media * rate + 999) // 1000
    video = track(17, minf=info, scale=1000, duration=media, version=version,
                  edts=edits, track_duration=movie_ticks)
    header = timed(b"mvhd", version, rate, movie_ticks)
    return box(b"mdat", b"".join(SAMPLES)) + box(b"moov", header + video)


class Trim(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "in.mp4"
        self.dst = self.root / "new clip.mp4"
        self.src.write_bytes(source())

    def run_cut(self, start="0.3", end="0.900000", code=0, path=None):
        args = [self.exe, "-i", path or self.src, "-ss", start, "-to", end,
                "-c", "copy", self.dst]
        result = subprocess.run(args, env={"PATH": ""}, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, code, result)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(bool(result.stderr), bool(code))
        if code and code != 3:
            self.assertEqual(list(self.root.iterdir()), [self.src])

    def test_metadata(self):
        for version in (0, 1):
            with self.subTest(version=version):
                self.src.write_bytes(source(version, rate=7))
                self.run_cut()
                data = self.dst.read_bytes()
                self.assertEqual(data[48:data.index(b"moov") - 4], b"".join(SAMPLES[2:5]))
                self.assertIn(timed(b"mdhd", version, 1000, 600), data)
                self.assertIn(timed(b"mvhd", version, 7, 5), data)
                self.assertIn(timed(b"tkhd", version, 17, 5), data)
                self.assertIn(rows(b"stts", [(1, 300), (1, 100), (1, 200)], "II"), data)
                self.assertIn(rows(b"stss", [(1,), (3,)], "I"), data)
                self.assertIn(sizes(13, 7, 7), data)
                self.assertIn(offsets(48, 61, 68), data)
                self.assertNotIn(b"edts", data)
                self.assertNotIn(b"co64", data)
                self.dst.unlink()

    def test_long_track(self):
        self.src.write_bytes(source(version=1, deltas=(1_500_000_000,) * 6))
        self.run_cut("3000000", "9000000")
        data = self.dst.read_bytes()
        for tag, word in ((b"mdhd", 1000), (b"mvhd", 1000), (b"tkhd", 17)):
            self.assertIn(timed(tag, 1, word, 6_000_000_000), data)

    def test_end_and_no_replace(self):
        self.run_cut("0.700", "1")
        data = self.dst.read_bytes()
        self.assertEqual(data[48:data.index(b"moov") - 4], IDR + P)
        self.run_cut("0", "1", 3)
        self.assertEqual(self.dst.read_bytes(), data)
        self.dst.unlink()
        self.run_cut("0", "0.1")
        self.assertIn(sizes(7), self.dst.read_bytes())

    def test_usage(self):
        for bad in ("", "-1", "0.", ".1", "0.0000000", "0..1", "1e-1",
                    "18446744073710", "0.9", "1"):
            with self.subTest(start=bad):
                self.run_cut(bad, code=2)

    def test_no_rounding(self):
        for start, end in (("0.1", "0.9"), ("0.2", "1"), ("0.299999", "1"),
                           ("0.3", "0.601"), ("0", "1.000001"), ("0.3", "1.1")):
            with self.subTest(start=start, end=end):
                self.run_cut(start, end, 5)

    def test_reject_unsafe(self):
        cases = [
            (pair(), 5),
            (source(sync=(1, 5)), 5),
            (source(sync=(1, 3, 4)), 5),
            (source(extra=rows(b"ctts", [(6, 2)], "II")), 5),
            (source(extra=box(b"sdtp", bytes(10))), 5),
            (source(edits=box(b"edts", rows(b"elst", [(1000, 1, 1, 0)], "Iihh"))), 5),
            (source().replace(IDR, P), 5),
            (source().replace(IDR, bytes(7)), 4),
            (source(media=999), 4),
            (source(media=1001), 4),
            (source()[:-1], 4),
        ]
        for i, (data, code) in enumerate(cases):
            with self.subTest(case=i):
                self.src.write_bytes(data)
                self.run_cut(code=code)

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable fixtures for playback")
    def test_packets_and_decode(self):
        fixtures = Path(os.environ["RATTLE_FIXTURES"])
        for name in ("pair-end.mp4", "fragmented.mp4", "audio-end.mp4"):
            self.run_cut(code=5, path=fixtures / name)
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
            "testsrc2=s=160x90:r=25", "-frames:v", "75", "-c:v", "libx264",
            "-threads:v", "1", "-bf", "0", "-g", "25", "-sc_threshold", "0",
            "-video_track_timescale", "90000", "-movflags", "+faststart", self.src,
        ], check=True, timeout=20)
        self.run_cut("1", "2.36")
        selected = packets(self.src)[25:59]
        expected = [(h, size, flags, dts - 1, pts - 1, duration)
                    for h, size, flags, dts, pts, duration in selected]
        self.assertEqual(len(expected), 34)
        self.assertEqual(packets(self.dst), expected)
        self.assertNotIn(b"edts", self.dst.read_bytes())
        stride = 160 * 90 * 3 // 2
        self.assertEqual(frames(self.dst), frames(self.src)[25 * stride:59 * stride])


if __name__ == "__main__":
    Trim.exe = Path(sys.argv.pop(1)).resolve()
    unittest.main()
