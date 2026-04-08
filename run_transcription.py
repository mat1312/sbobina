"""
CLI runner for transcription with live progress display.
Uses ElevenLabs Scribe v2 — no chunking, single API call for any file length.
Fallback: OpenAI gpt-4o-transcribe.
"""

import sys
import threading
import time
import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from the project directory (handles CRLF correctly on Windows)
load_dotenv(Path(__file__).parent / ".env")

# Add ffmpeg to PATH if not already available
FFMPEG_DIR = r"C:\Users\OEM\Desktop\ffmpeg-2025-10-16-git-cd4b01707d-full_build\bin"
if FFMPEG_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")

sys.path.insert(0, str(Path(__file__).parent))
from transcriber import transcribe_file, get_audio_duration


SPINNER_FRAMES = ["|", "/", "-", "\\"]
VIDEOS_FOLDER = r"C:\Users\OEM\Videos"
OUTPUT_PATH = r"C:\Users\OEM\Desktop\trascrizione.txt"


def find_latest_mkv(folder: str) -> str | None:
    files = sorted(
        Path(folder).glob("*.mkv"),
        key=lambda f: f.stat().st_mtime,
        reverse=True
    )
    return str(files[0]) if files else None


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "?"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def clear_line():
    sys.stdout.write("\r" + " " * 70 + "\r")
    sys.stdout.flush()


def main():
    print()
    print("  Cerco l'ultima registrazione OBS...")
    video_path = find_latest_mkv(VIDEOS_FOLDER)

    if not video_path:
        print(f"  Nessun file .mkv trovato in {VIDEOS_FOLDER}")
        input("\n  Premi Invio per chiudere...")
        sys.exit(1)

    name = Path(video_path).name
    size_mb = Path(video_path).stat().st_size / (1024 * 1024)
    duration = get_audio_duration(video_path)

    print()
    print("  " + "=" * 50)
    print(f"  File    : {name}")
    print(f"  Peso    : {size_mb:.1f} MB")
    print(f"  Durata  : {format_duration(duration)}")
    print("  " + "=" * 50)
    print()

    start_time = time.time()
    result = {"text": None, "error": None, "model": "ElevenLabs Scribe v2"}
    done_event = threading.Event()

    def on_fallback():
        result["model"] = "OpenAI gpt-4o-transcribe (fallback)"

    def transcribe_worker():
        try:
            result["text"] = transcribe_file(video_path, language="it", _fallback_callback=on_fallback)
        except Exception as e:
            result["error"] = e
        finally:
            done_event.set()

    t = threading.Thread(target=transcribe_worker, daemon=True)
    t.start()

    frame = 0
    while not done_event.is_set():
        elapsed = time.time() - start_time
        sys.stdout.write(
            f"\r  {SPINNER_FRAMES[frame % len(SPINNER_FRAMES)]}  "
            f"Trascrizione in corso...  {elapsed:.0f}s"
        )
        sys.stdout.flush()
        frame += 1
        time.sleep(0.15)

    clear_line()
    elapsed = time.time() - start_time

    if result["error"]:
        print(f"  ERRORE: {result['error']}")
        input("\n  Premi Invio per chiudere...")
        sys.exit(1)

    text = result["text"]

    if not text:
        print("  ERRORE: la trascrizione è vuota. Verifica che il file contenga audio.")
        input("\n  Premi Invio per chiudere...")
        sys.exit(1)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(text)

    print(f"  Modello  : {result['model']}")
    print(f"  Tempo    : {elapsed:.1f}s")
    print(f"  Caratteri: {len(text)}")
    print(f"  Salvato  : {OUTPUT_PATH}")
    print()
    print("  " + "=" * 50)
    print()

    os.startfile(OUTPUT_PATH)


if __name__ == "__main__":
    main()
