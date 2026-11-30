"""Settings, read from environment variables (and a local `.env` file)."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ELEVENLABS_MODEL = "scribe_v3"
"""ElevenLabs' most accurate model for recorded audio (successor of `scribe_v2`)."""

OPENAI_TRANSCRIBE_MODEL = "gpt-transcribe"
"""Fallback engine, used only when ElevenLabs is unavailable."""

DEFAULT_SUMMARY_MODEL = "gpt-5.4-mini"
DEFAULT_LANGUAGE = "it"

# Limits documented for the `keyterms` parameter of the ElevenLabs batch API.
MAX_KEYTERMS = 1000
MAX_KEYTERM_CHARS = 50
MAX_KEYTERM_WORDS = 5
_FORBIDDEN_KEYTERM_CHARS = re.compile(r"[<>{}\[\]\\]")


@dataclass(frozen=True)
class Settings:
    elevenlabs_api_key: str | None = None
    openai_api_key: str | None = None
    language: str = DEFAULT_LANGUAGE
    output_dir: Path = Path.home() / "Documents" / "Sbobina"
    recordings_dir: Path = Path.home() / "Movies"
    summary_model: str = DEFAULT_SUMMARY_MODEL
    keyterms: tuple[str, ...] = ()
    allow_local_paths: bool = True
    password: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env

        def text(name: str) -> str | None:
            value = env.get(name, "").strip()
            return value or None

        def path(name: str, default: Path) -> Path:
            value = text(name)
            return Path(value).expanduser() if value else default

        keyterms = parse_keyterms(env.get("SBOBINA_KEYTERMS", ""))
        keyterms_file = text("SBOBINA_KEYTERMS_FILE")
        if keyterms_file:
            keyterms = parse_keyterms(
                "\n".join([*keyterms, Path(keyterms_file).expanduser().read_text("utf-8")])
            )

        return cls(
            elevenlabs_api_key=text("ELEVENLABS_API_KEY"),
            openai_api_key=text("OPENAI_API_KEY"),
            language=text("SBOBINA_LANGUAGE") or DEFAULT_LANGUAGE,
            output_dir=path("SBOBINA_OUTPUT_DIR", cls.output_dir),
            recordings_dir=path("SBOBINA_RECORDINGS_DIR", cls.recordings_dir),
            summary_model=text("SBOBINA_SUMMARY_MODEL") or DEFAULT_SUMMARY_MODEL,
            keyterms=keyterms,
            allow_local_paths=_flag(env.get("SBOBINA_ALLOW_LOCAL_PATHS"), default=True),
            password=text("SBOBINA_PASSWORD"),
        )

    @property
    def can_transcribe(self) -> bool:
        return bool(self.elevenlabs_api_key or self.openai_api_key)

    @property
    def can_summarize(self) -> bool:
        return bool(self.openai_api_key)


def parse_keyterms(raw: str) -> tuple[str, ...]:
    """Names and jargon the model should get right: one per line or comma-separated.

    Terms the API would reject are skipped instead of failing the whole request,
    and duplicates are dropped (case-insensitively), keeping the first spelling.
    """
    terms: list[str] = []
    seen: set[str] = set()

    for candidate in re.split(r"[\n,;]", raw):
        term = " ".join(candidate.split())
        if (
            not term
            or term.startswith("#")
            or len(term) > MAX_KEYTERM_CHARS
            or len(term.split()) > MAX_KEYTERM_WORDS
            or _FORBIDDEN_KEYTERM_CHARS.search(term)
            or term.casefold() in seen
        ):
            continue
        seen.add(term.casefold())
        terms.append(term)
        if len(terms) == MAX_KEYTERMS:
            break

    return tuple(terms)


def _flag(value: str | None, *, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}
