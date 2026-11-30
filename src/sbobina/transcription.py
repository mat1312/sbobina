"""From a recording to a transcript, with the speakers told apart.

ElevenLabs Scribe v3 does the work in a single request, whatever the length of
the file. If it fails after a couple of retries, and an OpenAI key is set, the
recording is cut into three-minute pieces and transcribed by OpenAI instead:
slower, and without speaker labels, but the call is not lost.
"""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

from sbobina.audio import (
    SUPPORTED_EXTENSIONS,
    chunk_ranges,
    duration_seconds,
    extract_audio,
    format_clock,
    has_video,
)
from sbobina.config import ELEVENLABS_MODEL, OPENAI_TRANSCRIBE_MODEL, Settings

ELEVENLABS_ENGINE = "ElevenLabs Scribe v3"
OPENAI_ENGINE = "OpenAI gpt-transcribe (riserva)"

# The fallback engine has an upload limit and gets slower on long inputs.
FALLBACK_CHUNK_SECONDS = 180.0

# A long recording can take minutes to come back: the default HTTP timeouts of
# the SDKs are shorter than that.
REQUEST_TIMEOUT_SECONDS = 30 * 60

RETRY_DELAYS_SECONDS = (2.0, 6.0)

T = TypeVar("T")


class TranscriptionError(RuntimeError):
    """The recording could not be turned into text."""


@dataclass
class Transcript:
    text: str
    engine: str
    speakers: int = 0
    duration: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def words(self) -> int:
        return len(self.text.split())


def transcribe(
    path: Path | str,
    settings: Settings,
    *,
    timestamps: bool = False,
    on_fallback: Callable[[str], None] | None = None,
) -> Transcript:
    """Transcribe an audio or video file.

    `timestamps` puts the time at which each speaker starts talking at the
    beginning of their turn. `on_fallback` is called with the reason when
    ElevenLabs fails and the OpenAI fallback takes over.
    """
    path = Path(path)
    if not path.is_file():
        raise TranscriptionError(f"File non trovato: {path}")
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise TranscriptionError(f"Formato non supportato: {path.suffix or path.name}")
    if not settings.can_transcribe:
        raise TranscriptionError(
            "Manca la chiave ElevenLabs: imposta ELEVENLABS_API_KEY "
            "(oppure OPENAI_API_KEY per usare solo la trascrizione di riserva)."
        )

    duration = duration_seconds(path)

    if settings.elevenlabs_api_key:
        try:
            return _transcribe_elevenlabs(path, settings, timestamps=timestamps, duration=duration)
        except Exception as error:
            reason = describe_error(error)
            if not settings.openai_api_key:
                raise TranscriptionError(
                    f"ElevenLabs non ha trascritto il file: {reason}"
                ) from error
            if on_fallback:
                on_fallback(reason)
            result = _transcribe_openai(path, settings, duration=duration)
            result.notes.insert(
                0,
                f"ElevenLabs non ha risposto ({reason}): usata la trascrizione di riserva, "
                "senza separazione dei parlanti.",
            )
            return result

    return _transcribe_openai(path, settings, duration=duration)


# --- ElevenLabs --------------------------------------------------------------


def _transcribe_elevenlabs(
    path: Path, settings: Settings, *, timestamps: bool, duration: float | None
) -> Transcript:
    from elevenlabs import ElevenLabs

    client = ElevenLabs(api_key=settings.elevenlabs_api_key, timeout=REQUEST_TIMEOUT_SECONDS)
    options: dict[str, Any] = {
        "model_id": ELEVENLABS_MODEL,
        "language_code": settings.language,
        "diarize": True,
        "timestamps_granularity": "word",
    }
    if settings.keyterms:
        options["keyterms"] = list(settings.keyterms)

    with tempfile.TemporaryDirectory(prefix="sbobina-") as workdir:
        # A video carries far more bytes than its sound track: uploading only
        # the audio turns a 100 MB screen recording into a 20 MB request.
        upload = path
        if has_video(path):
            upload = extract_audio(path, Path(workdir) / "audio.m4a", keep_quality=True)

        def request() -> Any:
            with upload.open("rb") as audio:
                return client.speech_to_text.convert(file=audio, **options)

        result = with_retries(request)

    words = list(_field(result, "words") or [])
    text = format_turns(words, timestamps=timestamps) or str(_field(result, "text") or "").strip()
    if not text:
        raise TranscriptionError("La trascrizione è vuota: il file contiene parlato?")

    speakers = {_field(w, "speaker_id") for w in words if _field(w, "type") == "word"}
    speakers.discard(None)
    return Transcript(
        text=text, engine=ELEVENLABS_ENGINE, speakers=len(speakers), duration=duration
    )


def format_turns(words: Iterable[Any], *, timestamps: bool = False) -> str:
    """Group Scribe's words into paragraphs, one per turn: `Speaker 1: ...`.

    Speakers are numbered in order of first appearance. Audio events such as
    laughter are left out. Returns an empty string when the words carry no
    speaker information, so that the caller can fall back to the plain text.
    """
    labels: dict[str, str] = {}
    turns: list[tuple[str, float, list[str]]] = []

    for word in words:
        kind = _field(word, "type") or "word"
        if kind == "audio_event":
            continue

        speaker = _field(word, "speaker_id")
        if kind == "word" and speaker is not None and (not turns or turns[-1][0] != speaker):
            labels.setdefault(speaker, f"Speaker {len(labels) + 1}")
            turns.append((speaker, float(_field(word, "start") or 0.0), []))

        if turns:
            turns[-1][2].append(str(_field(word, "text") or ""))

    paragraphs = []
    for speaker, start, pieces in turns:
        spoken = "".join(pieces).strip()
        if not spoken:
            continue
        prefix = f"[{format_clock(start)}] " if timestamps else ""
        paragraphs.append(f"{prefix}{labels[speaker]}: {spoken}")

    return "\n\n".join(paragraphs)


# --- OpenAI fallback ----------------------------------------------------------


def _transcribe_openai(path: Path, settings: Settings, *, duration: float | None) -> Transcript:
    if not settings.openai_api_key:
        raise TranscriptionError("Manca OPENAI_API_KEY per la trascrizione di riserva.")

    from openai import OpenAI

    client = OpenAI(api_key=settings.openai_api_key, max_retries=3, timeout=REQUEST_TIMEOUT_SECONDS)
    total = duration if duration is not None else duration_seconds(path)
    if not total:
        raise TranscriptionError(
            "Non riesco a misurare la durata del file, che serve per dividerlo in parti."
        )

    windows = chunk_ranges(total, FALLBACK_CHUNK_SECONDS)
    parts: list[str] = []
    notes: list[str] = []

    with tempfile.TemporaryDirectory(prefix="sbobina-") as workdir:
        for index, (start, length) in enumerate(windows):
            span = f"{format_clock(start)}-{format_clock(start + length)}"
            try:
                piece = extract_audio(path, Path(workdir) / f"part-{index:04d}.mp3", start, length)
                with piece.open("rb") as audio:
                    response = client.audio.transcriptions.create(
                        model=OPENAI_TRANSCRIBE_MODEL,
                        file=audio,
                        language=settings.language,
                        response_format="text",
                    )
            except Exception as error:
                # A missing piece is marked where it belongs: dropping it in
                # silence would hand over a transcript that looks complete.
                parts.append(f"[parte non trascritta: {span}]")
                notes.append(f"Parte {span} non trascritta: {describe_error(error)}")
                continue

            text = str(response).strip()
            if text:
                parts.append(text)

    if len(notes) == len(windows):
        raise TranscriptionError("Anche la trascrizione di riserva non è riuscita. " + notes[0])

    return Transcript(text=" ".join(parts), engine=OPENAI_ENGINE, duration=total, notes=notes)


# --- Helpers --------------------------------------------------------------------


def with_retries(
    action: Callable[[], T],
    *,
    delays: Iterable[float] = RETRY_DELAYS_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Run `action`, trying again after a transient failure (network, 429, 5xx)."""
    for delay in (*delays, None):
        try:
            return action()
        except Exception as error:
            if delay is None or not is_transient(error):
                raise
            sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover


def is_transient(error: BaseException) -> bool:
    """True for failures that may well pass on their own a few seconds later."""
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    if isinstance(status, int):
        return status in {408, 409, 425, 429} or status >= 500

    import httpx

    return isinstance(error, httpx.TransportError | TimeoutError | ConnectionError) or (
        type(error).__name__ in {"APIConnectionError", "APITimeoutError"}
    )


def describe_error(error: BaseException) -> str:
    status = getattr(error, "status_code", None)
    message = str(getattr(error, "body", None) or error).strip() or type(error).__name__
    message = " ".join(message.split())
    if len(message) > 200:
        message = message[:197] + "..."
    return f"HTTP {status}: {message}" if status else message


def _field(item: Any, name: str) -> Any:
    if isinstance(item, dict):
        return item.get(name)
    return getattr(item, name, None)
