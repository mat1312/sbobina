import os
from pathlib import Path
from typing import Any

import pytest

import sbobina.cli as cli
from sbobina.transcription import Transcript, TranscriptionError


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No real .env, no ffmpeg check, nothing opened on screen."""
    for name in list(os.environ):
        if name.startswith("SBOBINA_") or name.endswith("_API_KEY"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(cli, "load_environment", lambda: None)
    monkeypatch.setattr(cli, "require_ffmpeg", lambda: None)
    monkeypatch.setattr(cli, "open_file", lambda path: None)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "el-test")
    monkeypatch.setenv("SBOBINA_OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("SBOBINA_RECORDINGS_DIR", str(tmp_path / "recordings"))


def test_latest_recording_is_the_newest_video(tmp_path: Path) -> None:
    folder = tmp_path / "recordings"
    folder.mkdir()
    for index, name in enumerate(["old.mkv", "notes.txt", "new.mov", "older.mp4"]):
        path = folder / name
        path.write_bytes(b"x")
        os.utime(path, (1000 + index * 10, 1000 + index * 10))
    os.utime(folder / "older.mp4", (900, 900))

    assert cli.latest_recording(folder) == folder / "new.mov"
    assert cli.latest_recording(tmp_path / "missing") is None


def test_transcribes_a_file_and_saves_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, recording: Path
) -> None:
    seen: dict[str, Any] = {}

    def fake_transcribe(path: Path, settings: Any, **options: Any) -> Transcript:
        seen.update(path=path, language=settings.language, **options)
        return Transcript("Speaker 1: Ciao.", "ElevenLabs Scribe v3", speakers=1)

    monkeypatch.setattr(cli, "transcribe", fake_transcribe)

    assert cli.main([str(recording), "--timestamps", "--language", "en", "--no-open"]) == 0

    saved = tmp_path / "out" / "trascrizione-call.txt"
    assert saved.read_text("utf-8") == "Speaker 1: Ciao.\n"
    assert seen["path"] == recording
    assert seen["language"] == "en"
    assert seen["timestamps"] is True


def test_without_a_file_it_takes_the_latest_recording(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = tmp_path / "recordings"
    folder.mkdir()
    (folder / "2026-11-26 09-36-38.mov").write_bytes(b"x")
    monkeypatch.setattr(cli, "transcribe", lambda path, *_, **__: Transcript(path.name, "test"))

    assert cli.main(["--no-open"]) == 0
    assert (tmp_path / "out" / "trascrizione-2026-11-26 09-36-38.txt").is_file()


def test_errors_become_a_message_and_exit_code_1(
    monkeypatch: pytest.MonkeyPatch, recording: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing(*_: Any, **__: Any) -> Transcript:
        raise TranscriptionError("ElevenLabs non ha trascritto il file: HTTP 401")

    monkeypatch.setattr(cli, "transcribe", failing)

    assert cli.main([str(recording), "--no-open"]) == 1
    assert "HTTP 401" in capsys.readouterr().err


def test_a_summary_needs_an_openai_key(recording: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([str(recording), "--summary", "--no-open"]) == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err


def test_no_recordings_no_guessing(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--no-open"]) == 1
    assert "Nessuna registrazione" in capsys.readouterr().err
