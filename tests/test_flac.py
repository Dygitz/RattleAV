"""Compare FLAC to WAV conversion with the original samples and FFmpeg."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import wave

from flac_inputs import rejected, vectors


def encode(path, channels, pcm, predictor):
    subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "s16le", "-ar", "48000",
        "-ac", str(channels), "-i", "-", "-c:a", "flac", "-lpc_type", predictor,
        "-ch_mode", "indep", "-frame_size", "256", path,
    ], input=pcm, check=True, timeout=15)
    return path.read_bytes()


def generated(path):
    for channels in (1, 2):
        for label, mode, data in (
            ("silence", "fixed", bytes(2 * channels * 513)),
            ("verbatim", "none", struct.pack("<3h", -32767, 321, -255) * channels),
        ):
            blob = encode(path, channels, data, mode)
            yield f"{label}-{channels}", blob, 48000, channels, data


def reference(source):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror",
                                    "-i", source, "-f", "s16le", "-"], timeout=15)


def run(binary, root, external):
    source = root / "input.flac"
    output = root / "output.wav"
    command = [binary, "-i", source, "-c", "pcm_s16le", output]

    def convert(data):
        source.write_bytes(data)
        proc = subprocess.run(command, capture_output=True, env={"PATH": ""}, timeout=10)
        if source.read_bytes() != data or proc.stdout:
            raise AssertionError("input changed or command produced unexpected stdout")
        return proc

    accepted = list(vectors())
    if external:
        accepted.extend(generated(source))
    for name, data, rate, channels, pcm in accepted:
        proc = convert(data)
        if proc.returncode or proc.stderr:
            raise AssertionError((name, proc))
        with wave.open(str(output), "rb") as wav:
            count = len(pcm) // (channels * 2)
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) != (
                    channels, 2, rate, count):
                raise AssertionError(f"{name}: unexpected WAV format")
            if wav.readframes(count + 1) != pcm:
                raise AssertionError(f"{name}: wrong samples or interleaving")
        if external and reference(source) != pcm:
            raise AssertionError(f"{name}: disagrees with FFmpeg")
        if convert(data).returncode != 3:
            raise AssertionError("existing destination accepted")
        output.unlink()

    cases = list(rejected())
    if external:
        # Supply complete, decodable predictive frames as well as synthetic tags.
        ramp = struct.pack("<513h", *range(513))
        for predictor in ("fixed", "levinson"):
            data = encode(source, 1, ramp, predictor)
            if reference(source) != ramp:
                raise AssertionError(f"bad {predictor} reference")
            cases.append((predictor, data, "Unsupported"))
    for name, data, error in cases:
        proc = convert(data)
        code = 5 if error in ("Unsupported", "Limit") else 4
        if (proc.returncode != code or output.exists() or not proc.stderr or
                (error and error.lower().encode() not in proc.stderr.lower())):
            raise AssertionError((name, error, proc))

    with source.open("wb") as f:
        f.truncate(64 * 1024 * 1024 + 1)
    proc = subprocess.run(command, capture_output=True, timeout=5)
    if proc.returncode != 5 or output.exists():
        raise AssertionError("oversized input accepted")
    print(f"Checked {len(accepted)} FLAC conversions{' against FFmpeg' if external else ''} "
          f"and {len(cases) + 1} rejected inputs.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(sys.argv[1]).resolve(), Path(tmp), len(sys.argv) > 2)
