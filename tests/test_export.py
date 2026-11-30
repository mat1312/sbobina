from sbobina.export import latin1, summary_markdown, to_pdf
from sbobina.summary import MeetingSummary

SUMMARY = MeetingSummary(
    summary="Si è deciso di partire lunedì.",
    key_points=["Il documento va su carta intestata"],
    action_items=["Matteo: mandare la mail entro venerdì"],
)


def test_typographic_punctuation_survives_the_pdf_fonts() -> None:
    assert latin1("L’ha detto: “è pronto” — davvero…") == 'L\'ha detto: "è pronto" - davvero...'


def test_characters_outside_latin1_do_not_break_the_pdf() -> None:
    assert latin1("ok ✓") == "ok ?"


def test_pdf_with_and_without_summary() -> None:
    plain = to_pdf("Speaker 1: Ciao.\n\nSpeaker 2: Ciao!")
    full = to_pdf("Speaker 1: Ciao.", summary=SUMMARY, title="call del 26/11")

    assert plain.startswith(b"%PDF")
    assert full.startswith(b"%PDF")
    assert len(full) > len(plain)


def test_summary_as_markdown() -> None:
    text = summary_markdown(SUMMARY, title="Call")

    assert text.startswith("# Call\n")
    assert "## Sintesi\n\nSi è deciso di partire lunedì." in text
    assert "- Il documento va su carta intestata" in text
    assert "- [ ] Matteo: mandare la mail entro venerdì" in text


def test_empty_sections_are_left_out() -> None:
    text = summary_markdown(
        MeetingSummary(summary="Niente da fare.", key_points=[], action_items=[])
    )

    assert "Punti chiave" not in text
    assert "Da fare" not in text
