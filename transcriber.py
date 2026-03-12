"""
Modulo per la trascrizione audio/video usando OpenAI Whisper API.
Supporta file di qualsiasi dimensione tramite chunking con ffmpeg.
"""

import subprocess
import os
import math
import json
import tempfile
from pathlib import Path
from openai import OpenAI


def get_client() -> OpenAI:
    """Inizializza il client OpenAI con la API key dall'ambiente."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY non trovata nelle variabili d'ambiente")
    return OpenAI(api_key=api_key)


def get_audio_duration(file_path: str) -> float | None:
    """
    Ottieni la durata dell'audio in secondi usando ffprobe.
    Ritorna None se ffprobe non e' disponibile o c'e' un errore.
    """
    try:
        cmd = [
            'ffprobe', '-v', 'quiet', '-print_format', 'json',
            '-show_format', file_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        return float(data['format']['duration'])
    except (subprocess.CalledProcessError, FileNotFoundError, KeyError, json.JSONDecodeError):
        return None


def split_audio(file_path: str, chunk_duration: int = 180) -> list[str]:
    """
    Divide l'audio in chunk usando ffmpeg.

    Args:
        file_path: Percorso del file audio/video
        chunk_duration: Durata di ogni chunk in secondi (default 3 minuti)

    Returns:
        Lista dei percorsi dei file chunk creati
    """
    duration = get_audio_duration(file_path)
    if not duration:
        return []

    num_chunks = math.ceil(duration / chunk_duration)
    chunk_files = []
    temp_dir = tempfile.gettempdir()

    for i in range(num_chunks):
        start_time = i * chunk_duration
        chunk_file = os.path.join(temp_dir, f"stt_chunk_{i+1}.mp3")

        cmd = [
            'ffmpeg', '-i', file_path, '-ss', str(start_time),
            '-t', str(chunk_duration), '-acodec', 'libmp3lame',
            '-ar', '16000', '-ac', '1', '-y', chunk_file
        ]

        try:
            subprocess.run(cmd, capture_output=True, check=True)
            chunk_files.append(chunk_file)
        except subprocess.CalledProcessError:
            # Se fallisce un chunk, continua con gli altri
            continue

    return chunk_files


def cleanup_chunks(chunk_files: list[str]) -> None:
    """Rimuove i file chunk temporanei."""
    for chunk_file in chunk_files:
        try:
            if os.path.exists(chunk_file):
                os.remove(chunk_file)
        except OSError:
            pass


def transcribe_file(file_path: str, language: str = "it", progress_callback=None) -> str:
    """
    Trascrive un file audio/video.

    Args:
        file_path: Percorso del file da trascrivere
        language: Lingua dell'audio (default: italiano)
        progress_callback: Funzione opzionale chiamata con (current, total) per progress

    Returns:
        Testo trascritto
    """
    client = get_client()
    duration = get_audio_duration(file_path)

    # Se non abbiamo ffmpeg o il file e' piccolo, prova trascrizione diretta
    if duration is None or duration <= 180:
        return _transcribe_direct(client, file_path, language)

    # Dividi in chunk per file lunghi
    chunk_files = split_audio(file_path, chunk_duration=180)

    if not chunk_files:
        # Fallback a trascrizione diretta
        return _transcribe_direct(client, file_path, language)

    full_transcription = []
    total_chunks = len(chunk_files)

    try:
        for i, chunk_file in enumerate(chunk_files):
            if progress_callback:
                progress_callback(i, total_chunks)

            try:
                with open(chunk_file, "rb") as audio_file:
                    transcription = client.audio.transcriptions.create(
                        model="gpt-4o-transcribe",
                        file=audio_file,
                        language=language,
                        response_format="text"
                    )

                    chunk_text = transcription.strip()
                    if chunk_text:
                        full_transcription.append(chunk_text)
            except Exception:
                # Se un chunk fallisce, continua con gli altri
                continue

        if progress_callback:
            progress_callback(total_chunks, total_chunks)

    finally:
        cleanup_chunks(chunk_files)

    return " ".join(full_transcription)


def _transcribe_direct(client: OpenAI, file_path: str, language: str) -> str:
    """Trascrizione diretta senza chunking (per file piccoli o fallback)."""
    try:
        with open(file_path, "rb") as audio_file:
            transcription = client.audio.transcriptions.create(
                model="gpt-4o-transcribe",
                file=audio_file,
                language=language,
                response_format="text"
            )
            return transcription.strip()
    except Exception as e:
        raise RuntimeError(f"Errore nella trascrizione: {str(e)}")
