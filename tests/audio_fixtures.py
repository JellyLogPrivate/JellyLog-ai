import subprocess
import tempfile
from pathlib import Path


def make_m4a_recording(*, faststart: bool = False) -> bytes:
    with tempfile.TemporaryDirectory(prefix="jellylog-audio-test-") as directory:
        path = Path(directory) / "recording.m4a"
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                "-f", "lavfi", "-i", "sine=frequency=180:duration=20:sample_rate=44100",
                "-c:a", "aac", "-b:a", "128k",
                *(["-movflags", "+faststart"] if faststart else []), str(path),
            ],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
        )
        return path.read_bytes()
