"""Reproduce the two licensed crops used by the encoder benchmarks."""
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
import subprocess

IMAGES = {
    "china": "8378025ad2519d649d02e32bd98990db4ab572357d9f09841c2fbfbb4fefad29",
    "flower": "a77f6ec41e353afdf8bdff2ea981b2955535d8d83294f8cfa49cf4e423dd5638",
}


def crops():
    if find_spec("sklearn") is None:
        raise RuntimeError("Install scikit-learn 1.8.0 for the photo benchmarks")
    folder = Path(find_spec("sklearn").origin).parent / "datasets/images"
    for name, digest in IMAGES.items():
        path = folder / (name + ".jpg")
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"wrong photo version for {name}")
        data = subprocess.check_output([
            "ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-i", path,
            "-vf", "crop=128:128:256:148", "-threads", "1", "-pix_fmt", "yuv420p",
            "-f", "rawvideo", "-"], timeout=15)
        yield name, 128, 128, data
