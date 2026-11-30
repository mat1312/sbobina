from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

import sbobina.transcription as module
from sbobina.config import ELEVENLABS_MODEL, Settings
from sbobina.transcription import (
    Transcript,
    TranscriptionError,
    format_turns,
    is_transient,
    transcribe,
    with_retries,
)


def word(text: str, speaker: str | None, start: float = 0.0, kind: str = "word") -> dict:
    return {"text": text, "speaker_id": speaker, "start": start, "type": kind}


def spaced(*items: tuple[str, str, float]) -> list[dict]:
    """Words separated by spacing tokens, as Scribe returns them."""
    words: list[dict] = []
    for text, speaker, start in items:
        if words:
            words.append(word(" ", speaker, start, kind="spacing"))
        words.append(word(text, speaker, start))
    return words


class HttpError(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"status {status}")
        self.status_code = status


# --- formatting -------------------------------------------------------------


def test_turns_are_labelled_in_order_of_appearance() -> None:
    words = spaced(
        ("Ciao", "speaker_7", 0.0),
        ("a", "speaker_7", 0.4),
        ("tutti.", "speaker_7", 0.6),
        ("Ciao!", "speaker_2", 1.5),
        ("Allora,", "speaker_7", 3.0),
    )

    assert format_turns(words) == (
        "Speaker 1: Ciao a tutti.\n\nSpeaker 2: Ciao!\n\nSpeaker 1: Allora,"
    )


def test_turns_can_carry_their_start_time() -> None:
    words = spaced(("Buongiorno.", "speaker_0", 5.2), ("Eccomi.", "speaker_1", 65.0))

    assert format_turns(words, timestamps=True) == (
        "[00:05] Speaker 1: Buongiorno.\n\n[01:05] Speaker 2: Eccomi."
    )


def test_audio_events_are_left_out() -> None:
    words = [
        word("Sì", "speaker_0"),
        word(" ", "speaker_0", kind="spacing"),
        word("(risata)", "speaker_0", kind="audio_event"),
        word("certo.", "speaker_0"),
    ]

    assert format_turns(words) == "Speaker 1: Sì certo."


def test_without_speakers_there_is_nothing_to_format() -> None:
    assert format_turns(spaced(("Solo", None, 0), ("testo", None, 1))) == ""


# --- retries ------------------------------------------------------------------


def test_transient_failures_are_retried() -> None:
    calls = iter([HttpError(503), httpx.ConnectError("reset"), "ok"])
    waits: list[float] = []

    def action() -> str:
        outcome = next(calls)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    assert with_retries(action, delays=(1, 2), sleep=waits.append) == "ok"
    assert waits == [1, 2]


def test_a_rejected_key_is_not_retried() -> None:
    waits: list[float] = []

    def action() -> None:
        raise HttpError(401)

    with pytest.raises(HttpError):
        with_retries(action, delays=(1, 2), sleep=waits.append)
    assert waits == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (HttpError(429), True),
        (HttpError(500), True),
        (HttpError(400), False),
        (HttpError(401), False),
        (httpx.ReadTimeout("slow"), True),
        (ValueError("bad"), False),
    ],
)
def test_transient_errors(error: Exception, expected: bool) -> None:
    assert is_transient(error) is expected


# --- engines ------------------------------------------------------------------


def test_elevenlabs_gets_the_model_the_language_and_the_keyterms(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, recording: Path
) -> None:
    sent: dict[str, Any] = {}

    class FakeSpeechToText:
        def convert(self, file: Any, **options: Any) -> SimpleNamespace:
            sent.update(options)
            return SimpleNamespace(
                text="Ciao. Ciao!",
                words=spaced(("Ciao.", "speaker_0", 0), ("Ciao!", "speaker_1", 1)),
            )

    class FakeElevenLabs:
        def __init__(self, **_: Any) -> None:
            self.speech_to_text = FakeSpeechToText()

    monkeypatch.setattr("elevenlabs.ElevenLabs", FakeElevenLabs)
    monkeypatch.setattr(module, "duration_seconds", lambda _: 12.0)
    monkeypatch.setattr(module, "has_video", lambda _: False)
    settings = Settings(**{**settings.__dict__, "keyterms": ("Sbobina",)})

    result = transcribe(recording, settings)

    assert sent["model_id"] == ELEVENLABS_MODEL == "scribe_v3"
    assert sent["language_code"] == "it"
    assert sent["diarize"] is True
    assert sent["keyterms"] == ["Sbobina"]
    assert result.text == "Speaker 1: Ciao.\n\nSpeaker 2: Ciao!"
    assert result.speakers == 2
    assert result.duration == 12.0


def test_openai_takes_over_when_elevenlabs_fails(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, recording: Path
) -> None:
    def failing(*_: Any, **__: Any) -> Transcript:
        raise HttpError(500)

    reasons: list[str] = []
    monkeypatch.setattr(module, "_transcribe_elevenlabs", failing)
    monkeypatch.setattr(
        module, "_transcribe_openai", lambda *_, **__: Transcript("testo", module.OPENAI_ENGINE)
    )
    monkeypatch.setattr(module, "duration_seconds", lambda _: 5.0)

    result = transcribe(recording, settings, on_fallback=reasons.append)

    assert result.engine == module.OPENAI_ENGINE
    assert reasons == ["HTTP 500: status 500"]
    assert "senza separazione dei parlanti" in result.notes[0]


def test_without_an_openai_key_the_elevenlabs_error_is_reported(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, recording: Path
) -> None:
    def failing(*_: Any, **__: Any) -> Transcript:
        raise HttpError(401)

    monkeypatch.setattr(module, "_transcribe_elevenlabs", failing)
    monkeypatch.setattr(module, "duration_seconds", lambda _: 5.0)
    settings = Settings(**{**settings.__dict__, "openai_api_key": None})

    with pytest.raises(TranscriptionError, match="HTTP 401"):
        transcribe(recording, settings)


def test_a_failed_fallback_piece_is_marked_not_dropped(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, recording: Path
) -> None:
    replies = iter(["Prima parte.", HttpError(500), "Terza parte."])

    class FakeTranscriptions:
        def create(self, **_: Any) -> str:
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return reply

    class FakeOpenAI:
        def __init__(self, **_: Any) -> None:
            self.audio = SimpleNamespace(transcriptions=FakeTranscriptions())

    def fake_extract(source: Path, destination: Path, *_: Any, **__: Any) -> Path:
        destination.write_bytes(b"piece")
        return destination

    monkeypatch.setattr("openai.OpenAI", FakeOpenAI)
    monkeypatch.setattr(module, "extract_audio", fake_extract)
    monkeypatch.setattr(module, "duration_seconds", lambda _: 400.0)
    settings = Settings(**{**settings.__dict__, "elevenlabs_api_key": None})

    result = transcribe(recording, settings)

    assert result.text == "Prima parte. [parte non trascritta: 03:00-06:00] Terza parte."
    assert result.notes == ["Parte 03:00-06:00 non trascritta: HTTP 500: status 500"]


def test_files_that_cannot_be_transcribed_are_refused(settings: Settings, tmp_path: Path) -> None:
    with pytest.raises(TranscriptionError, match="non trovato"):
        transcribe(tmp_path / "missing.mp3", settings)

    notes = tmp_path / "notes.txt"
    notes.write_text("hello")
    with pytest.raises(TranscriptionError, match="non supportato"):
        transcribe(notes, settings)


def test_no_keys_no_transcription(recording: Path) -> None:
    with pytest.raises(TranscriptionError, match="ELEVENLABS_API_KEY"):
        transcribe(recording, Settings())
