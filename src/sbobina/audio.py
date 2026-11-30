"""The few things done with ffmpeg: measuring a file and cutting audio out of it."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path

SUPPORTED_EXTENSIONS = (
    ".mp3", ".mp4", ".m4a", ".wav", ".webm", ".ogg", ".opus", ".flac",
    ".mpeg", ".mpga", ".mkv", ".mov", ".aac",
)  # fmt: skip


class FfmpegMissingError(RuntimeError):
    def __init__(self) -> None:
        super().__init__(
            "ffmpeg non trovato. Installalo (macOS: `brew install ffmpeg`, "
            "Debian/Ubuntu: `apt install ffmpeg`) e riprova."
        )


def require_ffmpeg() -> None:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        raise FfmpegMissingError


def duration_seconds(path: Path) -> float | None:
    """Length of the media file, or None if ffprobe cannot tell."""
    if not shutil.which("ffprobe"):
        return None
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
            capture_output=True,
            text=True,
            check=True,
        )
        return float(json.loads(result.stdout)["format"]["duration"])
    except (subprocess.CalledProcessError, KeyError, ValueError):
        return None


def chunk_ranges(total: float, size: float) -> list[tuple[float, float]]:
    """Consecutive (start, length) windows covering `total` seconds."""
    if total <= 0:
        return []
    count = math.ceil(total / size)
    return [(i * size, min(size, total - i * size)) for i in range(count)]


def has_video(path: Path) -> bool:
    """True if the file has a real video stream (cover art does not count)."""
    if not shutil.which("ffprobe"):
        return False
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "quiet", "-print_format", "json", "-show_entries",
                "stream=codec_type:stream_disposition=attached_pic", str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )  # fmt: skip
        streams = json.loads(result.stdout).get("streams", [])
    except (subprocess.CalledProcessError, ValueError):
        return False
    return any(
        stream.get("codec_type") == "video"
        and not stream.get("disposition", {}).get("attached_pic")
        for stream in streams
    )


def extract_audio(
    source: Path,
    destination: Path,
    start: float = 0.0,
    length: float | None = None,
    *,
    keep_quality: bool = False,
) -> Path:
    """Write the sound of `source` (optionally a window of it) to `destination`.

    By default a mono 16 kHz MP3: speech models resample to 16 kHz anyway, and
    small pieces matter for APIs with an upload limit. With `keep_quality` the
    channels are kept and the audio is re-encoded as 128 kbps AAC, for the
    engine that does speaker separation.
    """
    require_ffmpeg()
    command = ["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", str(source)]
    if length is not None:
        command += ["-t", f"{length:.3f}"]
    command.append("-vn")
    if keep_quality:
        command += ["-c:a", "aac", "-b:a", "128k"]
    else:
        command += ["-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "64k"]
    command.append(str(destination))
    try:
        subprocess.run(command, capture_output=True, check=True)
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(
            f"ffmpeg non ha estratto l'audio: {detail[-1] if detail else error}"
        ) from error
    return destination


def format_clock(seconds: float) -> str:
    """`MM:SS`, or `H:MM:SS` from one hour on."""
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"
