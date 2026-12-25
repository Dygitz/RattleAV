"""Run the in-memory boundary tests. No media fixtures are needed."""
import subprocess
import sys

subprocess.run([sys.argv[1]], check=True, timeout=10)
print("PCM and image layout tests passed.")
