import shutil
import subprocess
from pathlib import Path

import pytest

from sbobina.config import Settings

needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg not installed"
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        elevenlabs_api_key="el-test",
        openai_api_key="oa-test",
        output_dir=tmp_path / "out",
        recordings_dir=tmp_path / "recordings",
    )


@pytest.fixture
def recording(tmp_path: Path) -> Path:
    """A file with a supported extension. Its content is never decoded."""
    path = tmp_path / "call.m4a"
    path.write_bytes(b"not really audio")
    return path


def make_tone(path: Path, seconds: float = 2.0, *, video: bool = False) -> Path:
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={seconds}",
    ]
    if video:
        command += ["-f", "lavfi", "-i", f"testsrc=size=64x64:rate=5:duration={seconds}"]
        command += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    command += ["-c:a", "aac", "-shortest", str(path)]
    subprocess.run(command, check=True, capture_output=True)
    return path
