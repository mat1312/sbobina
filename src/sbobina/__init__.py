"""Sbobina: turn call and meeting recordings into speaker-labelled transcripts.

"Sbobinare" is Italian for transcribing a recording, from the days when the
recording was a tape reel (una bobina).
"""

from sbobina.config import Settings
from sbobina.transcription import Transcript, TranscriptionError, transcribe

__all__ = ["Settings", "Transcript", "TranscriptionError", "transcribe"]
__version__ = "1.0.0"
