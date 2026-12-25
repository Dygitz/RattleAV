"""Exercise both PCM16 directions with an independent RIFF muxer and demuxer."""
import random
import subprocess


def compare(binary, root):
    source, raw, output = (root / name for name in ("ffmpeg.wav", "pcm.raw", "rattle.wav"))
    rng = random.Random(23)
    for hz in (8000, 16000, 22050, 44100, 48000, 96000):
        for channels in (1, 2):
            rate, count = str(hz), str(channels)
            pcm = rng.randbytes(2003 * 2 * channels)
            # FFmpeg may use WAVE_FORMAT_EXTENSIBLE at the higher sample rates.
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "s16le",
                            "-ar", rate, "-ac", count, "-i", "-", "-c:a", "pcm_s16le",
                            "-metadata", "comment=PCM reference", source],
                           input=pcm, check=True, timeout=15)
            info = subprocess.check_output([binary, source, raw], timeout=10)
            if info.decode().split() != [rate, count, "2003"] or raw.read_bytes() != pcm:
                raise AssertionError(f"read mismatch at {hz} Hz, {channels} channels")
            subprocess.run([binary, raw, output, rate, count], check=True, timeout=10)
            result = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error",
                                              "-i", output, "-f", "s16le", "-"], timeout=15)
            if result != pcm:
                raise AssertionError(f"write mismatch at {hz} Hz, {channels} channels")
    print("12 WAV files matched FFmpeg in both directions.")
