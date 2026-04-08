"""
Transcription module using ElevenLabs Scribe v2 API.
Supports files up to 3GB natively — no chunking required.
Summarization uses OpenAI GPT (separate concern).
"""

import subprocess
import os
import json
from openai import OpenAI
from elevenlabs import ElevenLabs
from pydantic import BaseModel


class MeetingSummary(BaseModel):
    summary: str
    key_points: list[str]
    action_items: list[str]


def get_elevenlabs_client() -> ElevenLabs:
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        raise ValueError("ELEVENLABS_API_KEY not found in environment variables")
    return ElevenLabs(api_key=api_key)


def get_openai_client() -> OpenAI:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY not found in environment variables")
    return OpenAI(api_key=api_key)


def get_audio_duration(file_path: str) -> float | None:
    """Get audio duration in seconds using ffprobe."""
    try:
        cmd = [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", file_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        return float(data["format"]["duration"])
    except (subprocess.CalledProcessError, FileNotFoundError, KeyError, json.JSONDecodeError):
        return None


def transcribe_file(file_path: str, language: str = "it", _fallback_callback=None) -> str:
    """
    Transcribe an audio/video file.
    Primary: ElevenLabs Scribe v2 (up to 3GB natively).
    Fallback: OpenAI gpt-4o-transcribe (chunked via ffmpeg for files > 3 min).

    Args:
        file_path: Path to the audio/video file
        language: ISO-639-1 language code (default: Italian)
        _fallback_callback: Optional callable invoked when fallback is triggered

    Returns:
        Transcribed text
    """
    try:
        client = get_elevenlabs_client()
        with open(file_path, "rb") as audio_file:
            result = client.speech_to_text.convert(
                file=audio_file,
                model_id="scribe_v2",
                language_code=language,
            )
        return result.text.strip()
    except Exception as primary_error:
        if _fallback_callback:
            _fallback_callback()
        print(f"\n[transcriber] ElevenLabs failed ({primary_error}), falling back to OpenAI...")
        return _transcribe_openai_fallback(file_path, language)


def _transcribe_openai_fallback(file_path: str, language: str) -> str:
    """Fallback transcription using OpenAI gpt-4o-transcribe with ffmpeg chunking."""
    import math
    import tempfile

    client = get_openai_client()
    duration = get_audio_duration(file_path)

    if duration is None or duration <= 180:
        return _transcribe_openai_direct(client, file_path, language)

    chunk_duration = 180
    num_chunks = math.ceil(duration / chunk_duration)
    chunks = []
    temp_dir = tempfile.gettempdir()

    for i in range(num_chunks):
        start_time = i * chunk_duration
        chunk_file = os.path.join(temp_dir, f"stt_fallback_chunk_{i}.mp3")
        cmd = [
            "ffmpeg", "-i", file_path, "-ss", str(start_time),
            "-t", str(chunk_duration), "-acodec", "libmp3lame",
            "-ar", "16000", "-ac", "1", "-y", chunk_file
        ]
        try:
            subprocess.run(cmd, capture_output=True, check=True)
            with open(chunk_file, "rb") as f:
                text = client.audio.transcriptions.create(
                    model="gpt-4o-transcribe",
                    file=f,
                    language=language,
                    response_format="text"
                )
                if text.strip():
                    chunks.append(text.strip())
        except Exception:
            continue
        finally:
            if os.path.exists(chunk_file):
                os.remove(chunk_file)

    return " ".join(chunks)


def _transcribe_openai_direct(client, file_path: str, language: str) -> str:
    """Direct OpenAI transcription without chunking."""
    try:
        with open(file_path, "rb") as audio_file:
            text = client.audio.transcriptions.create(
                model="gpt-4o-transcribe",
                file=audio_file,
                language=language,
                response_format="text"
            )
        return text.strip()
    except Exception as e:
        raise RuntimeError(f"Both ElevenLabs and OpenAI transcription failed: {str(e)}")


def summarize_transcription(text: str) -> MeetingSummary:
    """
    Generate a structured summary of the transcription using GPT.

    Args:
        text: Transcribed text

    Returns:
        MeetingSummary with summary, key_points and action_items
    """
    client = get_openai_client()

    system_prompt = (
        "Sei un assistente esperto nell'analisi di trascrizioni di call e riunioni. "
        "Analizza la trascrizione fornita e genera:\n"
        "- summary: un riassunto conciso della call (2-4 frasi)\n"
        "- key_points: i punti chiave discussi (lista)\n"
        "- action_items: le azioni da fare / prossimi passi emersi dalla call (lista). "
        "Se non ci sono azioni esplicite, lascia la lista vuota.\n"
        "Rispondi nella stessa lingua della trascrizione."
    )

    completion = client.chat.completions.parse(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        response_format=MeetingSummary,
    )

    result = completion.choices[0].message.parsed
    if not result:
        raise RuntimeError("Unable to generate summary")
    return result
