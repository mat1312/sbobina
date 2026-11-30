from pathlib import Path

from sbobina.config import DEFAULT_SUMMARY_MODEL, MAX_KEYTERMS, Settings, parse_keyterms


def test_settings_come_from_the_environment(tmp_path: Path) -> None:
    terms = tmp_path / "terms.txt"
    terms.write_text("# names the model gets wrong\nGiulia Bianchi\nScribe v3\n", "utf-8")

    settings = Settings.from_env(
        {
            "ELEVENLABS_API_KEY": " el ",
            "SBOBINA_LANGUAGE": "en",
            "SBOBINA_OUTPUT_DIR": "~/Transcripts",
            "SBOBINA_KEYTERMS": "Next.js, Groq",
            "SBOBINA_KEYTERMS_FILE": str(terms),
            "SBOBINA_ALLOW_LOCAL_PATHS": "false",
        }
    )

    assert settings.elevenlabs_api_key == "el"
    assert settings.openai_api_key is None
    assert settings.language == "en"
    assert settings.output_dir == Path.home() / "Transcripts"
    assert settings.keyterms == ("Next.js", "Groq", "Giulia Bianchi", "Scribe v3")
    assert settings.allow_local_paths is False
    assert settings.summary_model == DEFAULT_SUMMARY_MODEL
    assert settings.can_transcribe and not settings.can_summarize


def test_an_empty_environment_cannot_transcribe() -> None:
    settings = Settings.from_env({})

    assert not settings.can_transcribe
    assert settings.allow_local_paths is True
    assert settings.language == "it"


def test_keyterms_the_api_would_reject_are_skipped() -> None:
    raw = "\n".join(
        [
            "Vercel",
            "vercel",  # duplicate, different case
            "x" * 51,  # too long
            "one two three four five six",  # too many words
            "bad [term]",  # forbidden characters
            "  Visual   Studio  ",  # extra spaces are collapsed
        ]
    )

    assert parse_keyterms(raw) == ("Vercel", "Visual Studio")


def test_keyterms_stop_at_the_api_limit() -> None:
    raw = "\n".join(f"term{i}" for i in range(MAX_KEYTERMS + 50))

    assert len(parse_keyterms(raw)) == MAX_KEYTERMS
