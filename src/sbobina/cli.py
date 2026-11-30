"""Command line: `sbobina [FILE]`.

Without a file it transcribes the most recent screen recording (OBS saves them
in ~/Movies by default), which is the one-click "transcribe the call I just
had" case.
"""

from __future__ import annotations

import argparse
import dataclasses
import itertools
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

from sbobina import __version__
from sbobina.audio import FfmpegMissingError, format_clock, require_ffmpeg
from sbobina.config import Settings
from sbobina.export import summary_markdown, to_pdf
from sbobina.summary import SummaryError, summarize
from sbobina.transcription import Transcript, TranscriptionError, transcribe

RECORDING_EXTENSIONS = (".mkv", ".mov", ".mp4")


def main(argv: list[str] | None = None) -> int:
    load_environment()
    args = build_parser().parse_args(argv)

    settings = Settings.from_env()
    overrides = {}
    if args.language:
        overrides["language"] = args.language
    if args.output_dir:
        overrides["output_dir"] = args.output_dir.expanduser()
    settings = dataclasses.replace(settings, **overrides)

    try:
        require_ffmpeg()
        source = args.file or latest_recording(settings.recordings_dir)
        if source is None:
            raise TranscriptionError(
                f"Nessuna registrazione (.mkv, .mov, .mp4) in {settings.recordings_dir}. "
                "Indica un file: sbobina <percorso>"
            )
        source = source.expanduser()
        if args.summary and not settings.can_summarize:
            raise SummaryError("Per il riepilogo serve OPENAI_API_KEY.")
        return run(source, settings, args)
    except (TranscriptionError, SummaryError, FfmpegMissingError) as error:
        print(f"\n  Errore: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n  Interrotto.", file=sys.stderr)
        return 130


def run(source: Path, settings: Settings, args: argparse.Namespace) -> int:
    paths = output_paths(source, settings.output_dir)
    print_header(source)

    with Spinner("Trascrizione in corso") as spinner:
        result = transcribe(
            source,
            settings,
            timestamps=args.timestamps,
            on_fallback=lambda reason: spinner.say(
                f"ElevenLabs non risponde ({reason}): passo alla trascrizione di riserva."
            ),
        )

    paths["transcript"].parent.mkdir(parents=True, exist_ok=True)
    paths["transcript"].write_text(result.text + "\n", encoding="utf-8")
    written = [paths["transcript"]]

    summary = None
    if args.summary:
        with Spinner("Riepilogo in corso"):
            summary = summarize(result.text, settings)
        paths["summary"].write_text(summary_markdown(summary, title=source.stem), encoding="utf-8")
        written.append(paths["summary"])

    if args.pdf:
        paths["pdf"].write_bytes(to_pdf(result.text, summary=summary, title=source.stem))
        written.append(paths["pdf"])

    print_report(result, written)
    if args.print:
        print(result.text)
    if not args.no_open:
        open_file(written[1] if summary else written[0])
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sbobina",
        description="Trascrive una registrazione, con i parlanti separati.",
        epilog="Senza FILE trascrive l'ultima registrazione in SBOBINA_RECORDINGS_DIR (~/Movies).",
    )
    parser.add_argument("file", nargs="?", type=Path, help="file audio o video da trascrivere")
    parser.add_argument("-l", "--language", help="lingua del parlato, codice ISO (predefinita: it)")
    parser.add_argument("-o", "--output-dir", type=Path, help="cartella dove salvare i risultati")
    parser.add_argument(
        "-t", "--timestamps", action="store_true", help="metti l'ora di inizio a ogni intervento"
    )
    parser.add_argument(
        "-s", "--summary", action="store_true", help="scrivi anche il riepilogo (serve OpenAI)"
    )
    parser.add_argument("--pdf", action="store_true", help="salva anche un PDF")
    parser.add_argument("--print", action="store_true", help="stampa la trascrizione nel terminale")
    parser.add_argument("--no-open", action="store_true", help="non aprire il risultato alla fine")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def load_environment() -> None:
    """Read `.env` from the working directory, or from the project root of an
    editable install: the second is what makes `sbobina` work from anywhere."""
    found = find_dotenv(usecwd=True)
    if found:
        load_dotenv(found)
    project_env = Path(__file__).resolve().parents[2] / ".env"
    if project_env.is_file():
        load_dotenv(project_env)


def latest_recording(folder: Path) -> Path | None:
    if not folder.is_dir():
        return None
    candidates = [
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in RECORDING_EXTENSIONS
    ]
    return max(candidates, key=lambda path: path.stat().st_mtime, default=None)


def output_paths(source: Path, output_dir: Path) -> dict[str, Path]:
    return {
        "transcript": output_dir / f"trascrizione-{source.stem}.txt",
        "summary": output_dir / f"riepilogo-{source.stem}.md",
        "pdf": output_dir / f"trascrizione-{source.stem}.pdf",
    }


def print_header(source: Path) -> None:
    from sbobina.audio import duration_seconds

    duration = duration_seconds(source)
    size_mb = source.stat().st_size / (1024 * 1024) if source.is_file() else 0
    print()
    print(f"  File    {source.name}")
    print(f"  Peso    {size_mb:.1f} MB")
    print(f"  Durata  {format_clock(duration) if duration else '?'}")
    print()


def print_report(result: Transcript, written: list[Path]) -> None:
    speakers = f", {result.speakers} parlanti" if result.speakers else ""
    print(f"  Motore  {result.engine}{speakers}")
    print(f"  Testo   {result.words} parole")
    for note in result.notes:
        print(f"  Nota    {note}")
    for path in written:
        print(f"  Salvato {path}")
    print()


def open_file(path: Path) -> None:
    try:
        if sys.platform == "darwin":
            subprocess.run(["open", str(path)], check=False)
        elif sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.run(["xdg-open", str(path)], check=False)
    except OSError:
        pass


class Spinner:
    """A one-line progress indicator with elapsed time, shown only on a terminal."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.enabled = sys.stderr.isatty()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._spin, daemon=True)

    def __enter__(self) -> Spinner:
        self._started = time.monotonic()
        if self.enabled:
            self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        if self.enabled:
            self._thread.join()
            self._clear()

    def say(self, message: str) -> None:
        with self._lock:
            self._clear()
            print(f"  {message}", file=sys.stderr)

    def _spin(self) -> None:
        for frame in itertools.cycle("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"):
            if self._stop.wait(0.12):
                return
            elapsed = time.monotonic() - self._started
            with self._lock:
                sys.stderr.write(f"\r  {frame} {self.label}... {elapsed:.0f} s")
                sys.stderr.flush()

    def _clear(self) -> None:
        if self.enabled:
            sys.stderr.write("\r" + " " * 60 + "\r")
            sys.stderr.flush()


if __name__ == "__main__":
    raise SystemExit(main())
