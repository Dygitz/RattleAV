"""Compare complete AVC joins with two independent demuxes and decodes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_trim import (IDR, P, SAMPLES, avcc, frames, offsets, packets, pair,
                       rows, sequence, source, timed)


def changed(data, tag, offset):
    field = data.index(tag) + 4 + offset
    return data[:field] + bytes([data[field] ^ 1]) + data[field + 1:]


class Join(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a = self.root / "first.mp4"
        self.b = self.root / "second clip.mp4"
        self.out = self.root / "joined.mp4"
        self.a.write_bytes(source())
        self.b.write_bytes(source(version=1, rate=7))

    def join(self, code=0, args=None):
        if args is None:
            args = ["-concat", self.b, "-c", "copy", self.out]
        initial = set(self.root.iterdir())
        r = subprocess.run([self.exe, "-i", self.a, *args], capture_output=True,
                           timeout=20, env={"PATH": ""})
        self.assertEqual(r.returncode, code, r)
        self.assertEqual(r.stdout, b"")
        self.assertEqual(bool(r.stderr), bool(code))
        self.assertEqual(set(self.root.iterdir()), initial if code else initial | {self.out})

    def test_tables(self):
        self.a.write_bytes(source(rate=7, deltas=(100,) * 6))
        self.b.write_bytes(source(version=1, deltas=(200,) * 6))
        self.join()
        data = self.out.read_bytes()
        payload = b"".join(SAMPLES)
        self.assertEqual(data[48:data.index(b"moov") - 4], payload * 2)
        # A single rounding after the join gives ceil(1.8 * 7) = 13, not 5 + 9.
        self.assertIn(timed(b"mvhd", 0, 7, 13), data)
        self.assertIn(timed(b"tkhd", 0, 17, 13), data)
        self.assertIn(timed(b"mdhd", 0, 1000, 1800), data)
        self.assertIn(rows(b"stss", [(i,) for i in (1, 3, 5, 7, 9, 11)], "I"), data)
        self.assertIn(rows(b"stts", [(1, 100)] * 6 + [(1, 200)] * 6, "II"), data)
        samples = SAMPLES * 2
        positions = [48 + len(b"".join(samples[:i])) for i in range(len(samples))]
        self.assertIn(offsets(*positions), data)

    def test_duration_width(self):
        clip = source(deltas=(400_000_000,) * 6)
        self.a.write_bytes(clip)
        self.b.write_bytes(clip)
        self.join(5)
        self.a.write_bytes(source(version=1, deltas=(400_000_000,) * 6))
        self.join()
        self.assertIn(timed(b"mdhd", 1, 1000, 4_800_000_000), self.out.read_bytes())

    def test_incompatible_or_damaged(self):
        base = source()
        cases = [
            (pair(), 5), (source(sync=(3, 5)), 5), (base.replace(IDR, P, 1), 5),
            (changed(base, b"tkhd", 76), 5), (changed(base, b"mvhd", 36), 5),
            (changed(base, b"avc1", 24), 5),
            (changed(base, b"vmhd", 0), 5), (changed(base, b"vmhd", 5), 5),
            (base.replace(b"vmhd", b"free"), 4),
            (base.replace(avcc(sequence()), avcc(sequence(columns=11))), 5),
            (base.replace(timed(b"mdhd", 0, 1000, 1000),
                          timed(b"mdhd", 0, 2000, 2000)), 5),
            (source(media=999), 4), (base[:-1], 4),
        ]
        for i, (data, code) in enumerate(cases):
            with self.subTest(case=i):
                self.assertNotEqual(data, base)
                self.b.write_bytes(data)
                self.join(code)
        self.b.write_bytes(base)
        self.a.write_bytes(base.replace(IDR, P, 1))
        self.join(5)

    def test_publication(self):
        self.b.unlink()
        self.join(3)
        self.b.write_bytes(source())
        os.link(self.b, self.out)
        self.join(3)
        self.assertEqual(self.b.read_bytes(), source())
        self.out.unlink()
        self.join()
        original = self.out.read_bytes()
        self.join(3)
        self.assertEqual(self.out.read_bytes(), original)

    def test_usage(self):
        for args in ([], [self.b], [self.b, "-c", "copy"],
                     [self.b, "-c", "libx264", self.out],
                     [self.b, "-c", "copy", self.out, "extra"]):
            self.join(2, ["-concat", *args])
        self.join(5, ["-concat", "https://example.invalid/b", "-c", "copy", self.out])

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable fixtures for playback")
    def test_select_trim_and_rejoin(self):
        # Put audio first, select the video, then remove the middle GOP.
        audio = Path(os.environ["RATTLE_FIXTURES"]) / "audio-front.mp4"
        pair_path = self.root / "pair.mp4"
        video = self.root / "selected.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-i", audio, "-f", "lavfi",
            "-i", "testsrc2=s=160x96:r=25", "-map", "0:a", "-map", "1:v",
            "-frames:v", "30", "-c:a", "copy", "-c:v", "libx264", "-threads:v", "1",
            "-g", "10", "-bf", "0", "-sc_threshold", "0", pair_path,
        ], check=True, timeout=20)

        def copy(path, destination, *args):
            subprocess.run([self.exe, "-i", path, *args, "-c", "copy", destination],
                           check=True, timeout=20, env={"PATH": ""})

        copy(pair_path, video, "-map", "0:1")
        self.a.unlink()
        self.b.unlink()
        copy(video, self.a, "-ss", "0", "-to", "0.4")
        copy(video, self.b, "-ss", "0.8", "-to", "1.2")
        self.join()
        original = packets(video)
        keep = original[:10] + original[20:]
        result = packets(self.out)
        self.assertEqual([p[:3] for p in result], [p[:3] for p in keep])
        self.assertEqual([p[3:] for p in result], [p[3:] for p in original[:20]])
        stride = 160 * 96 * 3 // 2
        pixels = frames(pair_path)
        self.assertEqual(frames(self.out), pixels[:10 * stride] + pixels[20 * stride:])

    @unittest.skipUnless(os.environ.get("RATTLE_FIXTURES"), "enable fixtures for playback")
    def test_packets_and_decode(self):
        for path, count, ident, clock, extra in (
                (self.a, 37, 17, 1000, []),
                (self.b, 24, 6, 2000, ["-vf", "hflip", "-movflags", "+faststart"])):
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
                "-i", "testsrc2=s=160x96:r=25", "-frames:v", str(count),
                "-c:v", "libx264", "-threads:v", "1", "-g", "10", "-bf", "0",
                "-sc_threshold", "0", "-video_track_timescale", "90000",
                "-streamid", f"0:{ident}", "-use_stream_ids_as_track_ids", "1",
                "-movie_timescale", str(clock), *extra, path,
            ], check=True, timeout=20)
        self.join()
        first, second = packets(self.a), packets(self.b)
        self.assertEqual((len(first), len(second)), (37, 24))
        shift = sum(p[-1] for p in first)
        expected = first + [(h, n, flags, dts + shift, pts + shift, duration)
                            for h, n, flags, dts, pts, duration in second]
        self.assertEqual(packets(self.out), expected)
        self.assertEqual(frames(self.out), frames(self.a) + frames(self.b))
        info = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "stream=id,time_base,duration_ts",
            "-of", "json", self.out], timeout=20))
        stream, = info["streams"]
        self.assertEqual(int(stream["id"], 0), 17)
        self.assertEqual(stream["time_base"], "1/90000")
        self.assertEqual(stream["duration_ts"], 61 * 3600)
        data = self.out.read_bytes()
        self.assertNotIn(b"btrt", data[data.index(b"moov"):])


if __name__ == "__main__":
    Join.exe = Path(sys.argv.pop(1)).resolve()
    unittest.main()
