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
from transcriber import transcribe_file, get_audio_duration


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


def create_pdf(text: str) -> bytes:
    """Genera un PDF minimale con il testo trascritto."""
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.set_auto_page_break(auto=True, margin=15)

    # Gestisci caratteri speciali
    safe_text = text.encode('latin-1', 'replace').decode('latin-1')
    pdf.multi_cell(0, 7, safe_text)

    return bytes(pdf.output())


def main():
    st.title("🎙️ Speech to Text")
    st.markdown("Carica un file audio o video per trascriverlo automaticamente.")

    # Verifica API key
    if not os.environ.get("OPENAI_API_KEY"):
        st.error("⚠️ OPENAI_API_KEY non configurata. Aggiungi la variabile d'ambiente.")
        st.stop()

    # File uploader
    uploaded_file = st.file_uploader(
        "Trascina qui il tuo file",
        type=["mp3", "mp4", "wav", "m4a", "webm", "ogg", "flac", "mpeg", "mpga"],
        help="Formati supportati: MP3, MP4, WAV, M4A, WebM, OGG, FLAC"
    )

    if uploaded_file is not None:
        # Mostra info file
        file_size_mb = uploaded_file.size / (1024 * 1024)
        st.info(f"📁 **{uploaded_file.name}** ({file_size_mb:.1f} MB)")

        # Bottone trascrivi
        if st.button("🔄 Trascrivi", type="primary", use_container_width=True):
            # Salva file temporaneo
            suffix = Path(uploaded_file.name).suffix
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(uploaded_file.getbuffer())
                tmp_path = tmp.name

            try:
                # Progress bar
                progress_bar = st.progress(0, text="Preparazione...")
                status_text = st.empty()

                def update_progress(current, total):
                    if total > 0:
                        progress = current / total
                        progress_bar.progress(progress, text=f"Trascrizione chunk {current}/{total}...")

                # Ottieni durata se disponibile
                duration = get_audio_duration(tmp_path)
                if duration:
                    status_text.text(f"Durata audio: {duration/60:.1f} minuti")

                # Esegui trascrizione
                progress_bar.progress(0.1, text="Avvio trascrizione...")

                transcription = transcribe_file(
                    tmp_path,
                    language="it",
                    progress_callback=update_progress
                )

                progress_bar.progress(1.0, text="Completato!")
                status_text.empty()

                # Salva in session state
                st.session_state['transcription'] = transcription
                st.session_state['filename'] = uploaded_file.name

            except Exception as e:
                st.error(f"❌ Errore: {str(e)}")

            finally:
                # Cleanup file temporaneo
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    # Mostra risultato se disponibile
    if 'transcription' in st.session_state and st.session_state['transcription']:
        st.markdown("---")
        st.subheader("📝 Trascrizione")

        transcription = st.session_state['transcription']

        # Text area con il testo (copiabile)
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
            # Copia - usa st.code che ha icona copia integrata
            if st.button("📋 Mostra per copiare", use_container_width=True):
                st.code(transcription, language=None)

        with col2:
            # Download PDF
            pdf_bytes = create_pdf(transcription)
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
