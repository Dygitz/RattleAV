"""Exercise the stream-copy CLI and its output publication boundary on Linux."""
import ctypes
import json
import os
from pathlib import Path
import resource
import select
import signal
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fixtures"))
from roundtrip import compare, probe
from writer.inputs import box, pair, sparse, stream
from movie_cases import timed


def limit_output():
    # Make the kernel fail an actual write partway through the media payload.
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (512, 512))


class StreamCopy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "original 🎞.mp4"
        self.source.write_bytes(pair())
        self.dest = self.root / "copy.mp4"

    def command(self, src=None, dst=None):
        return [self.exe, "-i", src or self.source, "-c", "copy", dst or self.dest]

    def run_command(self, argv, code=0, **opts):
        result = subprocess.run(argv, cwd=self.root, stdin=subprocess.DEVNULL, env={"PATH": ""},
                                capture_output=True, timeout=15, **opts)
        self.assertEqual(result.returncode, code, result)
        self.assertEqual(result.stdout, b"")
        if code:
            label = {2: "usage", 3: "io", 4: "malformed", 5: "unsupported"}[code]
            self.assertRegex(result.stderr.decode(), rf"^rattleav: {label}: [^\r\n]+\n\Z")
        else:
            self.assertEqual(result.stderr, b"")
        return result.stderr

    def test_help_and_usage(self):
        help_text = subprocess.check_output([self.exe, "--help"], timeout=5)
        self.assertIn(b"-c copy", help_text)
        for args in [[], ["-i", self.source], ["-i", self.source, "-c", "copy"],
                     ["-i", self.source, "-c", "libx264", self.dest],
                     ["-i", self.source, "-c:v", "copy", self.dest],
                     ["-i", self.source, "-c", "copy", self.dest, "-y"]]:
            with self.subTest(args=args):
                self.run_command([self.exe, *args], 2)
                self.assertFalse(self.dest.exists())

    def mapped(self, *indices):
        args = self.command()
        args[3:3] = [arg for i in indices for arg in ("-map", f"0:{i}")]
        return args

    def test_map_syntax(self):
        prefix = [self.exe, "-i", self.source]
        suffix = ["-c", "copy", self.dest]
        for value in ("0:", "1:0", "0:+1", "0:-1", "0: 1", "0:v", "0:2", "0:1:0",
                      "0:4294967295", "0:4294967296", "0:０", "0", ""):
            with self.subTest(value=value):
                self.run_command([*prefix, "-map", value, *suffix], 2)
        for args in (self.mapped(0, 1, 0), self.mapped(1, "01"), self.mapped(0, 2),
                     [*prefix, "-map"], [*prefix, "-map", *suffix],
                     [*prefix, "-map", "0:0", "-map", "0:1", "-c", "pcm_s16le", self.dest],
                     [*prefix, "-map", "0:1", "-c", "copy", "-f", "hls", self.dest]):
            self.run_command(args, 2)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_map_order_and_publication(self):
        # The original stream IDs are 53 (audio) and 12 (video).
        for indices, payload in [((0,), b"bbaa"), ((1,), b"CDEVXYZ"),
                                 ((1, 0), b"CDEVXYZbbaa"), ((0, 1), b"bbaaCDEVXYZ")]:
            with self.subTest(indices=indices):
                self.run_command(self.mapped(*indices))
                data = self.dest.read_bytes()
                self.assertEqual(data[48:data.index(b"moov") - 4], payload)
                self.assertEqual(data.count(b"trak"), len(indices))
                self.run_command(self.mapped(1), 3)
                self.assertEqual(self.dest.read_bytes(), data)
                self.dest.unlink()
        self.run_command(self.mapped(0, 1), 3, preexec_fn=limit_output)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_map_duration(self):
        # tkhd durations are already in movie ticks. Include both widths,
        # the unknown sentinel and the largest finite version 0 duration.
        for version, duration, expected in [(0, 123, 123), (0, 0, 0),
                                           (0, 2**32-1, 2**32-1),
                                           (1, 2**32-1, 2**64-1),
                                           (0, 2**32-2, 2**32-2)]:
            audio = stream(53, [8], [2], audio=True).replace(
                timed(b"tkhd", 0, 53, 1000), timed(b"tkhd", 0, 53, duration))
            video = stream(12, [10], [2])
            movie = timed(b"mvhd", version, 1000, 9999)
            self.source.write_bytes(box(b"mdat", b"AAVV") + box(b"moov", movie + audio + video))
            self.run_command(self.mapped(0))
            self.assertIn(timed(b"mvhd", version, 1000, expected), self.dest.read_bytes())
            self.dest.unlink()

        third = stream(22, [12], [2]).replace(
            timed(b"tkhd", 0, 22, 1000), timed(b"tkhd", 0, 22, 1500))
        short = stream(53, [8], [2], audio=True).replace(
            timed(b"tkhd", 0, 53, 1000), timed(b"tkhd", 0, 53, 700))
        movie = timed(b"mvhd", 0, 1000, 1500)
        self.source.write_bytes(box(b"mdat", b"AAVVZZ") + box(b"moov", movie + short + video + third))
        for indices in [(0, 1), (1, 0)]:
            self.run_command(self.mapped(*indices))
            self.assertIn(timed(b"mvhd", 0, 1000, 1000), self.dest.read_bytes())
            self.dest.unlink()

        # Never truncate a finite 64-bit track duration or turn it into the
        # all-ones sentinel when the input movie header uses 32-bit fields.
        for ticks in (2**32-1, 2**32+1):
            audio = stream(53, [8], [2], audio=True)
            body = audio[8:].replace(timed(b"tkhd", 0, 53, 1000), timed(b"tkhd", 1, 53, ticks))
            for version in (0, 1):
                movie = timed(b"mvhd", version, 1000, 9999)
                self.source.write_bytes(box(b"mdat", b"AAVV") + box(b"moov", movie + box(b"trak", body) + video))
                if version == 0:
                    self.run_command(self.mapped(0), 5)
                    self.assertFalse(self.dest.exists())
                else:
                    self.run_command(self.mapped(0))
                    self.assertIn(timed(b"mvhd", 1, 1000, ticks), self.dest.read_bytes())
                    self.dest.unlink()

    def test_map_validation_scope(self):
        # Validate headers for the whole movie, but never require a decoder
        # configuration from an omitted track. The error identifies source order.
        self.source.write_bytes(pair().replace(b"avc1", b"zzz1"))
        message = self.run_command(self.mapped(1, 0), 5)
        self.assertIn(b"track 2", message)
        self.assertFalse(self.dest.exists())
        self.run_command(self.mapped(0))
        self.dest.unlink()
        self.source.write_bytes(pair(handler=b"text"))
        self.run_command(self.mapped(0), 5)
        self.assertFalse(self.dest.exists())

    def test_map_generated_tracks(self):
        if not self.fixtures:
            self.skipTest("enable fixtures to check mapped track contents")
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
            "testsrc2=size=96x64:rate=25:duration=2", "-f", "lavfi", "-i",
            "anullsrc=r=48000:cl=stereo:d=0.75", "-map", "1:a", "-map", "0:v",
            "-c:v", "libx264", "-threads:v", "1", "-bf", "2", "-c:a", "aac",
            "-streamid", "0:53", "-streamid", "1:12", "-use_stream_ids_as_track_ids", "1",
            self.source,
        ], check=True, timeout=30)
        before = [probe(self.source, raw) for raw in (True, False)]
        self.assertEqual([track["id"] for track in before[0]], [53, 12])
        for indices, seconds in [((0,), "0.750000"), ((1,), "2.000000"), ((1, 0), "2.000000")]:
            with self.subTest(indices=indices):
                self.run_command(self.mapped(*indices))
                for raw, source in zip((True, False), before):
                    compare([source[i] for i in indices], probe(self.dest, raw))
                report = subprocess.check_output([self.probe, "-show_format", self.dest], timeout=10)
                self.assertEqual(json.loads(report)["format"]["duration"], seconds)
                self.dest.unlink()

    def test_copy_and_no_overwrite(self):
        original = self.source.read_bytes()
        self.run_command(self.command())
        complete = self.dest.read_bytes()
        self.assertNotEqual(complete, original)
        self.assertIn(b"bbaaCDEVXYZ", complete)
        self.run_command(self.command(), 3)
        self.run_command(self.command(dst=self.source), 3)
        self.assertEqual(self.dest.read_bytes(), complete)
        self.assertEqual(self.source.read_bytes(), original)

    def test_hardlink_symlink_and_dangling_symlink(self):
        os.link(self.source, self.dest)
        self.run_command(self.command(), 3)
        self.assertTrue(self.dest.samefile(self.source))
        self.dest.unlink()
        for target in (self.source, self.root / "absent"):
            self.dest.symlink_to(target)
            self.run_command(self.command(), 3)
            self.assertTrue(self.dest.is_symlink())
            self.dest.unlink()
        self.assertFalse((self.root / "absent").exists())
        self.assertEqual(self.source.read_bytes(), pair())

    def test_missing_invalid_and_unsupported_inputs(self):
        self.run_command(self.command(src="no\nsuch.mp4"), 3)
        self.run_command(self.command(dst="missing/out.mp4"), 3)
        self.run_command(self.command(src="-"), 5)
        self.run_command(self.command(src="https://example.invalid/stream"), 5)
        os.mkfifo(self.root / "pipe")
        self.run_command(self.command(src="pipe"), 5)
        for data, code in [(pair()[:-1], 4), (pair(handler=b"text"), 5)]:
            self.source.write_bytes(data)
            message = self.run_command(self.command(), code)
            if code == 5:
                self.assertIn(b"track 2", message)
            self.assertFalse(self.dest.exists())
            self.assertEqual(self.source.read_bytes(), data)

    def test_write_failure(self):
        sparse(self.source, 65536)
        self.run_command(self.command(), 3, preexec_fn=limit_output)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_interrupt_after_first_write(self):
        # Watch a private directory containing only the anonymous output. Send
        # SIGTERM after the first modification, without depending on a sleep.
        sparse(self.source, 256 * 1024**2)
        out = self.root / "output"
        out.mkdir()
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.inotify_init1(os.O_CLOEXEC)
        self.assertGreaterEqual(fd, 0)
        self.addCleanup(os.close, fd)
        self.assertGreaterEqual(libc.inotify_add_watch(fd, os.fsencode(out), 2), 0)  # IN_MODIFY
        with subprocess.Popen(self.command(dst=out / "partial.mp4")) as proc:
            try:
                self.assertTrue(select.select([fd], [], [], 10)[0], "no payload write observed")
                proc.terminate()
                self.assertEqual(proc.wait(timeout=5), -signal.SIGTERM)
            finally:
                if proc.poll() is None:
                    proc.kill()
        self.assertEqual(list(out.iterdir()), [])
        self.assertGreater(self.source.stat().st_size, 256 * 1024**2)

    def test_racing_writers(self):
        with subprocess.Popen(self.command(), stderr=subprocess.PIPE) as first, \
             subprocess.Popen(self.command(), stderr=subprocess.PIPE) as second:
            codes = sorted([first.wait(timeout=10), second.wait(timeout=10)])
        self.assertEqual(codes, [0, 3])
        self.assertIn(b"bbaaCDEVXYZ", self.dest.read_bytes())

    def test_generated_files(self):
        if not self.fixtures:
            self.skipTest("set RATTLE_FIXTURES to compare generated files")
        for name in ("video-front.mp4", "audio-end.mp4", "pair-end.mp4", "audio-first.mp4"):
            source = self.fixtures / name
            self.run_command(self.command(source, self.dest))
            opts = ["-show_streams", "-of", "json"]
            before = subprocess.check_output([self.probe, *opts, source], timeout=10)
            after = subprocess.check_output([self.probe, *opts, self.dest], timeout=10)
            self.assertEqual(before, after, name)
            self.dest.unlink()


if __name__ == "__main__":
    StreamCopy.exe = Path(sys.argv.pop(1)).resolve()
    StreamCopy.probe = Path(sys.argv.pop(1)).resolve()
    fixtures = os.getenv("RATTLE_FIXTURES")
    StreamCopy.fixtures = Path(fixtures).resolve() if fixtures else None
    unittest.main()
