"""
Speech-to-Text App con Streamlit
Trascrive file audio/video usando OpenAI Whisper API.
"""

import streamlit as st
import tempfile
import os
from pathlib import Path
from dotenv import load_dotenv
from fpdf import FPDF

# Carica variabili d'ambiente da .env
load_dotenv()

# Import locale (dopo load_dotenv)
from transcriber import transcribe_file, get_audio_duration, summarize_transcription


# Configurazione pagina
st.set_page_config(
    page_title="Speech to Text",
    page_icon="🎙️",
    layout="centered"
)

# Stile CSS custom
st.markdown("""
<style>
    .stTextArea textarea {
        font-family: 'Segoe UI', sans-serif;
        font-size: 14px;
    }
    .main > div {
        padding-top: 2rem;
    }
</style>
""", unsafe_allow_html=True)


def create_pdf(text: str, summary=None) -> bytes:
    """Genera un PDF con trascrizione e riepilogo opzionale."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    def safe(t: str) -> str:
        return t.encode('latin-1', 'replace').decode('latin-1')

    # Riepilogo (se presente, lo mette prima)
    if summary:
        pdf.set_font("Helvetica", "B", size=14)
        pdf.cell(0, 10, "Riepilogo", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

        pdf.set_font("Helvetica", "B", size=11)
        pdf.cell(0, 7, "Sintesi", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=11)
        pdf.multi_cell(0, 7, safe(summary.summary))
        pdf.ln(4)

        if summary.key_points:
            pdf.set_font("Helvetica", "B", size=11)
            pdf.cell(0, 7, "Punti chiave", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            for point in summary.key_points:
                pdf.multi_cell(0, 7, safe(f"  - {point}"))
            pdf.ln(4)

        if summary.action_items:
            pdf.set_font("Helvetica", "B", size=11)
            pdf.cell(0, 7, "Azioni da fare", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=11)
            for item in summary.action_items:
                pdf.multi_cell(0, 7, safe(f"  - {item}"))
            pdf.ln(4)

        pdf.set_font("Helvetica", "B", size=14)
        pdf.cell(0, 10, "Trascrizione completa", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(0, 7, safe(text))

    return bytes(pdf.output())


def main():
    st.title("🎙️ Speech to Text")
    st.markdown("Carica un file audio o video per trascriverlo automaticamente.")

    # Verifica API keys
    if not os.environ.get("ELEVENLABS_API_KEY"):
        st.error("⚠️ ELEVENLABS_API_KEY non configurata. Aggiungi la variabile d'ambiente.")
        st.stop()
    if not os.environ.get("OPENAI_API_KEY"):
        st.error("⚠️ OPENAI_API_KEY non configurata (necessaria per il riepilogo). Aggiungi la variabile d'ambiente.")
        st.stop()

    # Sorgente file: upload o percorso locale
    supported_ext = [".mp3", ".mp4", ".wav", ".m4a", ".webm", ".ogg", ".flac", ".mpeg", ".mpga", ".mkv"]

    tab1, tab2 = st.tabs(["📤 Upload file", "📁 Percorso locale"])

    with tab1:
        uploaded_file = st.file_uploader(
            "Trascina qui il tuo file",
            type=[e.lstrip(".") for e in supported_ext],
            help="Formati supportati: MP3, MP4, WAV, M4A, WebM, OGG, FLAC, MKV"
        )

    with tab2:
        local_path = st.text_input(
            "Percorso del file",
            placeholder=r"es. C:\Users\...\input.mp4",
            help="Per file grandi che non si possono caricare via browser"
        )

    # Determina il file da trascrivere
    file_path = None
    filename = None
    needs_cleanup = False

    if local_path:
        lp = Path(local_path.strip())
        if not lp.exists():
            st.error(f"❌ File non trovato: {lp}")
        elif lp.suffix.lower() not in supported_ext:
            st.error(f"❌ Formato non supportato: {lp.suffix}")
        else:
            file_size_mb = lp.stat().st_size / (1024 * 1024)
            st.info(f"📁 **{lp.name}** ({file_size_mb:.1f} MB)")
            file_path = str(lp)
            filename = lp.name
    elif uploaded_file is not None:
        file_size_mb = uploaded_file.size / (1024 * 1024)
        st.info(f"📁 **{uploaded_file.name}** ({file_size_mb:.1f} MB)")
        # Salva file temporaneo
        suffix = Path(uploaded_file.name).suffix
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(uploaded_file.getbuffer())
            file_path = tmp.name
        filename = uploaded_file.name
        needs_cleanup = True

    if file_path and st.button("🔄 Trascrivi", type="primary", use_container_width=True):
        try:
            # Durata file
            duration = get_audio_duration(file_path)
            if duration:
                st.caption(f"Durata audio: {duration/60:.1f} minuti")

            # Trascrizione con spinner (ElevenLabs gestisce il file in un'unica chiamata)
            with st.spinner("Trascrizione in corso con ElevenLabs Scribe v2..."):
                transcription = transcribe_file(file_path, language="it")

            st.success("Trascrizione completata!")

            # Salva in session state
            st.session_state['transcription'] = transcription
            st.session_state['filename'] = filename

        except Exception as e:
            st.error(f"❌ Errore: {str(e)}")

        finally:
            if needs_cleanup:
                try:
                    os.unlink(file_path)
                except OSError:
                    pass

    # Mostra risultato se disponibile
    if 'transcription' in st.session_state and st.session_state['transcription']:
        st.markdown("---")

        transcription = st.session_state['transcription']

        # --- Riepilogo automatico ---
        if st.button("✨ Genera riepilogo", type="primary", use_container_width=True):
            with st.spinner("Generazione riepilogo in corso..."):
                try:
                    summary = summarize_transcription(transcription)
                    st.session_state['summary'] = summary
                except Exception as e:
                    st.error(f"❌ Errore nel riepilogo: {str(e)}")

        if 'summary' in st.session_state:
            summary = st.session_state['summary']

            st.subheader("📋 Riepilogo")

            st.markdown("**Sintesi**")
            st.write(summary.summary)

            if summary.key_points:
                st.markdown("**Punti chiave**")
                for point in summary.key_points:
                    st.markdown(f"- {point}")

            if summary.action_items:
                st.markdown("**Azioni da fare**")
                for item in summary.action_items:
                    st.markdown(f"- [ ] {item}")

        # --- Trascrizione ---
        st.subheader("📝 Trascrizione")

        st.text_area(
            "Risultato",
            value=transcription,
            height=300,
            label_visibility="collapsed"
        )

        # Statistiche
        char_count = len(transcription)
        word_count = len(transcription.split())
        st.caption(f"📊 {word_count} parole, {char_count} caratteri")

        # Bottoni download
        col1, col2 = st.columns(2)

        with col1:
            if st.button("📋 Mostra per copiare", use_container_width=True):
                st.code(transcription, language=None)

        with col2:
            summary_data = st.session_state.get('summary', None)
            pdf_bytes = create_pdf(transcription, summary=summary_data)
            filename = st.session_state.get('filename', 'audio')
            pdf_filename = Path(filename).stem + "_trascrizione.pdf"

            st.download_button(
                label="📄 Scarica PDF",
                data=pdf_bytes,
                file_name=pdf_filename,
                mime="application/pdf",
                use_container_width=True
            )


if __name__ == "__main__":
    main()
