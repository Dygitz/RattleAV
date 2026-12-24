"""Exercise the generator from a clean directory and check its failure modes."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        for name in ("generate.py", "expected.json"):
            shutil.copy(Path(__file__).with_name(name), cls.root)
        subprocess.run([sys.executable, "generate.py"], cwd=cls.root, check=True)

    def check_rejected(self, path, replacement, error):
        original = path.read_bytes()
        self.addCleanup(path.write_bytes, original)
        path.write_bytes(replacement)
        result = subprocess.run([sys.executable, "generate.py", "--check"],
                                cwd=self.root, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(error, result.stderr)
        self.assertEqual(path.read_bytes(), replacement)

    def test_wrong_layout(self):
        media = self.root / "generated"
        self.check_rejected(media / "audio-front.mp4", (media / "audio-end.mp4").read_bytes(),
                            "wrong moov placement")

    def test_missing_fragment(self):
        media = self.root / "generated"
        self.check_rejected(media / "fragmented.mp4", (media / "video-front.mp4").read_bytes(),
                            "unexpected fragmentation state")

    def test_missing_truncation(self):
        media = self.root / "generated"
        self.check_rejected(media / "truncated.mp4", (media / "pair-end.mp4").read_bytes(),
                            "moov box extending past EOF")

    def test_snapshot_drift(self):
        snapshot = self.root / "expected.json"
        changed = snapshot.read_bytes().replace(b'"48000"', b'"44100"', 1)
        self.check_rejected(snapshot, changed, '"sample_rate": "44100"')


if __name__ == "__main__":
    unittest.main()
