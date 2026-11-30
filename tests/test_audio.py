from pathlib import Path

import pytest

from sbobina.audio import chunk_ranges, duration_seconds, extract_audio, format_clock, has_video
from tests.conftest import make_tone, needs_ffmpeg


def test_chunks_cover_the_whole_recording() -> None:
    assert chunk_ranges(400, 180) == [(0, 180), (180, 180), (360, 40)]
    assert chunk_ranges(180, 180) == [(0, 180)]
    assert chunk_ranges(0, 180) == []


@pytest.mark.parametrize(
    ("seconds", "expected"), [(0, "00:00"), (59.9, "00:59"), (754, "12:34"), (3725, "1:02:05")]
)
def test_clock(seconds: float, expected: str) -> None:
    assert format_clock(seconds) == expected


@needs_ffmpeg
def test_measures_and_cuts_real_audio(tmp_path: Path) -> None:
    tone = make_tone(tmp_path / "tone.m4a", seconds=3)

    assert duration_seconds(tone) == pytest.approx(3, abs=0.1)
    assert not has_video(tone)

    piece = extract_audio(tone, tmp_path / "piece.mp3", start=1, length=1)
    assert duration_seconds(piece) == pytest.approx(1, abs=0.1)


@needs_ffmpeg
def test_keeps_only_the_sound_of_a_video(tmp_path: Path) -> None:
    video = make_tone(tmp_path / "screen.mp4", seconds=2, video=True)
    assert has_video(video)

    sound = extract_audio(video, tmp_path / "sound.m4a", keep_quality=True)
    assert not has_video(sound)
    assert duration_seconds(sound) == pytest.approx(2, abs=0.15)


def test_an_unreadable_file_has_no_duration(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp3"
    broken.write_bytes(b"nope")

    assert duration_seconds(broken) is None
    assert not has_video(broken)
