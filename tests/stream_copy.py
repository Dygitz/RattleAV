"""Exercise the stream-copy CLI and its output publication boundary on Linux."""
import ctypes
import os
from pathlib import Path
import resource
import select
import signal
import subprocess
import sys
import tempfile
import unittest

from writer.inputs import pair, sparse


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
