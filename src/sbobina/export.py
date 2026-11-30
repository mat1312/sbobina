"""Transcripts and summaries as files: Markdown and PDF."""

from __future__ import annotations

from fpdf import FPDF

from sbobina.summary import MeetingSummary

# The built-in PDF fonts only cover Latin-1. Italian accents are in it, the
# typographic punctuation that models and people paste around is not: without
# this table every curly quote would print as a question mark.
_TYPOGRAPHY = str.maketrans(
    {
        "\u2018": "'",  # left single quote
        "\u2019": "'",  # apostrophe
        "\u201a": "'",  # low single quote
        "\u201c": '"',  # left double quote
        "\u201d": '"',  # right double quote
        "\u201e": '"',  # low double quote
        "\u2013": "-",  # en dash
        "\u2014": "-",  # em dash
        "\u2026": "...",  # ellipsis
        "\u00a0": " ",  # no-break space
        "\u202f": " ",  # narrow no-break space
        "\u2022": "-",  # bullet
    }
)


def latin1(text: str) -> str:
    return text.translate(_TYPOGRAPHY).encode("latin-1", "replace").decode("latin-1")


def summary_markdown(summary: MeetingSummary, title: str | None = None) -> str:
    lines = [f"# {title}", ""] if title else []
    lines += ["## Sintesi", "", summary.summary.strip(), ""]
    if summary.key_points:
        lines += ["## Punti chiave", "", *(f"- {point}" for point in summary.key_points), ""]
    if summary.action_items:
        lines += ["## Da fare", "", *(f"- [ ] {item}" for item in summary.action_items), ""]
    return "\n".join(lines)


def to_pdf(text: str, *, summary: MeetingSummary | None = None, title: str | None = None) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(left=20, top=20, right=20)
    pdf.set_title(latin1(title or "Trascrizione"))
    pdf.set_creator("Sbobina")
    pdf.add_page()

    def heading(label: str, size: int = 13) -> None:
        pdf.set_font("Helvetica", "B", size=size)
        pdf.multi_cell(0, 8, latin1(label), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

    def paragraph(body: str) -> None:
        pdf.set_font("Helvetica", size=10.5)
        pdf.multi_cell(0, 5.6, latin1(body), new_x="LMARGIN", new_y="NEXT")

    if title:
        heading(title, size=16)
        pdf.ln(2)

    if summary:
        heading("Sintesi")
        paragraph(summary.summary)
        pdf.ln(3)
        for label, items, mark in (
            ("Punti chiave", summary.key_points, "-"),
            ("Da fare", summary.action_items, "[ ]"),
        ):
            if not items:
                continue
            heading(label)
            for item in items:
                paragraph(f"{mark} {item}")
            pdf.ln(3)
        heading("Trascrizione")

    for block in text.split("\n\n"):
        paragraph(block)
        pdf.ln(2)

    return bytes(pdf.output())
