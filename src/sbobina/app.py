"""Web interface: `streamlit run src/sbobina/app.py`."""

from __future__ import annotations

import dataclasses
import hmac
import tempfile
from pathlib import Path

import streamlit as st

from sbobina.audio import SUPPORTED_EXTENSIONS, format_clock
from sbobina.cli import load_environment
from sbobina.config import Settings
from sbobina.export import summary_markdown, to_pdf
from sbobina.summary import MeetingSummary, SummaryError, summarize
from sbobina.transcription import Transcript, TranscriptionError, transcribe

LANGUAGES = {
    "it": "Italiano",
    "en": "Inglese",
    "es": "Spagnolo",
    "fr": "Francese",
    "de": "Tedesco",
    "pt": "Portoghese",
}


def main() -> None:
    st.set_page_config(page_title="Sbobina", page_icon=":material/graphic_eq:", layout="centered")
    load_environment()
    settings = Settings.from_env()

    if settings.password and not unlocked(settings.password):
        return

    st.title("Sbobina")
    st.caption(
        "Dalla registrazione di una call al resoconto: trascrizione con i parlanti "
        "separati, riepilogo e cose da fare."
    )

    if not settings.can_transcribe:
        st.error("Manca la chiave: imposta ELEVENLABS_API_KEY (e OPENAI_API_KEY per il riepilogo).")
        st.stop()

    source = choose_source(settings)

    left, right = st.columns(2, vertical_alignment="bottom")
    language = left.selectbox(
        "Lingua del parlato",
        options=list(LANGUAGES),
        index=list(LANGUAGES).index(settings.language) if settings.language in LANGUAGES else 0,
        format_func=lambda code: LANGUAGES[code],
    )
    timestamps = right.toggle("Ora di inizio di ogni intervento")

    if st.button(
        "Trascrivi",
        type="primary",
        icon=":material/graphic_eq:",
        disabled=source is None,
        width="stretch",
    ):
        run_transcription(source, dataclasses.replace(settings, language=language), timestamps)

    result: Transcript | None = st.session_state.get("transcript")
    if result:
        show_result(result, settings)


def unlocked(password: str) -> bool:
    if st.session_state.get("unlocked"):
        return True
    st.title("Sbobina")
    attempt = st.text_input("Password", type="password")
    if attempt and hmac.compare_digest(attempt, password):
        st.session_state["unlocked"] = True
        st.rerun()
    elif attempt:
        st.error("Password sbagliata.")
    return False


def choose_source(settings: Settings) -> tuple[str, bytes | Path] | None:
    """The file to transcribe: uploaded bytes, or a path on this computer."""
    extensions = [ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS]
    labels = [":material/upload_file: Carica un file"]
    if settings.allow_local_paths:
        labels.append(":material/folder_open: Percorso sul computer")
    tabs = st.tabs(labels)

    with tabs[0]:
        uploaded = st.file_uploader(
            "Registrazione",
            type=extensions,
            help="Audio o video: MP3, M4A, WAV, MP4, MOV, MKV e altri.",
            label_visibility="collapsed",
        )

    local = None
    if settings.allow_local_paths:
        with tabs[1]:
            typed = st.text_input(
                "Percorso del file",
                placeholder="~/Movies/registrazione.mov",
                help="Per i file troppo grandi da caricare dal browser.",
            )
            if typed.strip():
                candidate = Path(typed.strip()).expanduser()
                if not candidate.is_file():
                    st.error(f"File non trovato: {candidate}")
                elif candidate.suffix.lower() not in SUPPORTED_EXTENSIONS:
                    st.error(f"Formato non supportato: {candidate.suffix}")
                else:
                    local = candidate

    if local:
        return local.name, local
    if uploaded is not None:
        return uploaded.name, uploaded.getvalue()
    return None


def run_transcription(
    source: tuple[str, bytes | Path], settings: Settings, timestamps: bool
) -> None:
    name, content = source
    st.session_state.pop("summary", None)

    with st.status("Trascrizione in corso...", expanded=False) as status:
        try:
            if isinstance(content, Path):
                result = transcribe(content, settings, timestamps=timestamps)
            else:
                with tempfile.TemporaryDirectory(prefix="sbobina-") as workdir:
                    path = Path(workdir) / Path(name).name
                    path.write_bytes(content)
                    result = transcribe(path, settings, timestamps=timestamps)
        except TranscriptionError as error:
            status.update(label="Trascrizione non riuscita", state="error")
            st.error(str(error))
            return
        status.update(label="Trascrizione completata", state="complete")

    st.session_state["transcript"] = result
    st.session_state["filename"] = name


def show_result(result: Transcript, settings: Settings) -> None:
    name = st.session_state.get("filename", "registrazione")
    stem = Path(name).stem

    st.divider()
    facts = [result.engine]
    if result.speakers:
        facts.append(f"{result.speakers} parlanti")
    if result.duration:
        facts.append(format_clock(result.duration))
    facts.append(f"{result.words} parole")
    st.caption(" · ".join(facts))
    for note in result.notes:
        st.warning(note, icon=":material/info:")

    summary: MeetingSummary | None = st.session_state.get("summary")
    if summary is None:
        if st.button(
            "Scrivi il riepilogo",
            icon=":material/summarize:",
            disabled=not settings.can_summarize,
            help=None if settings.can_summarize else "Serve OPENAI_API_KEY.",
            width="stretch",
        ):
            with st.spinner("Riepilogo in corso..."):
                try:
                    st.session_state["summary"] = summarize(result.text, settings)
                except SummaryError as error:
                    st.error(str(error))
                except Exception as error:
                    st.error(f"Il riepilogo non è riuscito: {error}")
            st.rerun()
    else:
        st.subheader("Riepilogo")
        st.write(summary.summary)
        if summary.key_points:
            st.markdown("**Punti chiave**")
            st.markdown("\n".join(f"- {point}" for point in summary.key_points))
        if summary.action_items:
            st.markdown("**Da fare**")
            st.markdown("\n".join(f"- [ ] {item}" for item in summary.action_items))

    st.subheader("Trascrizione")
    st.text_area("Trascrizione", value=result.text, height=360, label_visibility="collapsed")

    columns = st.columns(3 if summary else 2)
    columns[0].download_button(
        "Testo",
        data=result.text.encode("utf-8"),
        file_name=f"trascrizione-{stem}.txt",
        mime="text/plain",
        icon=":material/download:",
        width="stretch",
    )
    columns[1].download_button(
        "PDF",
        data=to_pdf(result.text, summary=summary, title=stem),
        file_name=f"trascrizione-{stem}.pdf",
        mime="application/pdf",
        icon=":material/picture_as_pdf:",
        width="stretch",
    )
    if summary:
        columns[2].download_button(
            "Riepilogo",
            data=summary_markdown(summary, title=stem).encode("utf-8"),
            file_name=f"riepilogo-{stem}.md",
            mime="text/markdown",
            icon=":material/summarize:",
            width="stretch",
        )


main()
