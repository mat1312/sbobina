# Sbobina

[![CI](https://github.com/mat1312/sbobina/actions/workflows/ci.yml/badge.svg)](https://github.com/mat1312/sbobina/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-3776ab)
![License](https://img.shields.io/badge/license-MIT-green)

> **sbobinare** (Italian, verb): to transcribe a recording. From *bobina*, the tape reel it used to be on.

Sbobina turns the recording of a call or a meeting into a transcript with the speakers told apart, a short summary and the list of things to do. It was built for Italian calls and works in the 90+ languages its speech model supports.

<p align="center">
  <img src="docs/screenshot-summary.jpg" width="49%" alt="Summary, key points and action items of a call">
  <img src="docs/screenshot-transcript.jpg" width="49%" alt="Speaker-labelled transcript with timestamps and downloads">
</p>

## What it does

- **Who said what.** Every turn is labelled (`Speaker 1`, `Speaker 2`, ...), optionally with the time it starts.
- **Any length, one request.** A two-hour call is a single API call. Video files are reduced to their audio track first: a 23-minute screen recording of 108 MB uploads as 22 MB.
- **Meeting notes.** A summary, the key points and the action items, written only from what was actually said.
- **Files you can share.** Plain text, Markdown and PDF.
- **A call is never silently lost.** Network errors are retried. If the main engine is down, a second one takes over, and any part it cannot transcribe is marked in place instead of being dropped.
- **Two ways in.** A command line that transcribes your latest screen recording with one click, and a small web app.

## How it works

```mermaid
flowchart LR
    A["Recording<br/>audio or video"] -- "video" --> B["Audio track only<br/>(ffmpeg)"]
    A -- "audio" --> C
    B --> C["ElevenLabs Scribe v3<br/>speaker diarization"]
    C -- "down after retries" --> D["OpenAI gpt-transcribe<br/>3-minute pieces"]
    C --> E["Speaker turns"]
    D --> E
    E --> F["Summary and action items<br/>(OpenAI)"]
    E --> G["TXT, Markdown, PDF"]
    F --> G
```

| Module | Responsibility |
| --- | --- |
| [`transcription.py`](src/sbobina/transcription.py) | ElevenLabs request, retries, fallback, grouping words into speaker turns |
| [`audio.py`](src/sbobina/audio.py) | ffmpeg: duration, audio extraction, cutting the fallback pieces |
| [`summary.py`](src/sbobina/summary.py) | Structured summary with OpenAI (Pydantic schema) |
| [`export.py`](src/sbobina/export.py) | Markdown and PDF |
| [`cli.py`](src/sbobina/cli.py) / [`app.py`](src/sbobina/app.py) | Command line and Streamlit interfaces |
| [`config.py`](src/sbobina/config.py) | Settings from environment variables |

## Quick start

You need Python 3.11 or newer, [ffmpeg](https://ffmpeg.org) and an [ElevenLabs](https://elevenlabs.io) API key. An OpenAI key is optional: it enables summaries and the fallback engine.

```bash
git clone https://github.com/mat1312/sbobina.git
cd sbobina
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env    # then add your API keys
```

## Command line

```bash
sbobina call.m4a                # transcript saved in ~/Documents/Sbobina
sbobina                         # the latest screen recording in ~/Movies
sbobina call.mov -s -t --pdf    # plus summary, timestamps and a PDF
sbobina --help
```

```text
  File    call.m4a
  Peso    0.5 MB
  Durata  00:47

  Motore  ElevenLabs Scribe v3, 2 parlanti
  Testo   128 parole
  Salvato /Users/you/Documents/Sbobina/trascrizione-call.txt
```

```text
[00:00] Speaker 1: Ciao Marco, allora facciamo il punto sul lancio della nuova app di prenotazioni della palestra.

[00:06] Speaker 2: Sì, certo. La versione di prova è già pronta, l'ho mandata ieri sera ad alcuni clienti.

[00:14] Speaker 1: Perfetto, ci sono già dei riscontri?
```

On macOS, [`scripts/macos/install-launchers.sh`](scripts/macos/install-launchers.sh) puts two launchers in `~/Applications`: one transcribes the latest recording when double-clicked, the other transcribes the file it is given.

## Web app

```bash
streamlit run src/sbobina/app.py
```

Upload a file (or give its path, for recordings too large for the browser), pick the language, and get the transcript, the summary and the downloads.

## Configuration

Everything is read from environment variables, or from a `.env` file ([example](.env.example)).

| Variable | Default | Purpose |
| --- | --- | --- |
| `ELEVENLABS_API_KEY` | | Transcription with speaker labels |
| `OPENAI_API_KEY` | | Summaries and fallback transcription |
| `SBOBINA_LANGUAGE` | `it` | Language spoken in the recordings |
| `SBOBINA_OUTPUT_DIR` | `~/Documents/Sbobina` | Where the command line saves its files |
| `SBOBINA_RECORDINGS_DIR` | `~/Movies` | Where it looks for the latest recording |
| `SBOBINA_KEYTERMS` / `SBOBINA_KEYTERMS_FILE` | | Names and jargon to get right (billed as an add-on) |
| `SBOBINA_SUMMARY_MODEL` | `gpt-5.4-mini` | Model for summaries |
| `SBOBINA_ALLOW_LOCAL_PATHS` | `true` | Web app: allow transcribing files by path |
| `SBOBINA_PASSWORD` | | Web app: ask for a password |

## Design decisions

**Scribe v3 as the engine.** It is ElevenLabs' most accurate model for recorded audio: their documentation reports 27% fewer word errors than Scribe v2 on the FLEURS benchmark, at the same price. Two spot checks agreed. On four minutes of a real Italian call it fixed mistakes Scribe v2 made and answered in 7 seconds instead of 23; on the demo call above, Scribe v2 invented half a sentence. Spot checks, not a benchmark.

**No automatic speaker names.** The API can infer names from the conversation. On a real call it gave one speaker the name of the person they were talking to. In meeting notes a wrong name is worse than `Speaker 2`, so the option stays off, and the summary prompt only uses a name when the transcript makes it clear.

**A fallback that admits gaps.** The fallback engine has an upload limit, so the recording is cut into three-minute pieces. If a piece fails, the transcript says `[parte non trascritta: 03:00-06:00]` where it was missing. A transcript that looks complete but is not is the worst possible outcome for meeting notes.

**Retries only where they help.** Network errors, rate limits and server errors are retried with a short backoff; a rejected key is not.

**Safe to deploy.** On a server the web app should not read arbitrary paths: the included Railway/Nixpacks configuration turns that off, and `SBOBINA_PASSWORD` keeps strangers from spending your credits.

## Costs

ElevenLabs lists Scribe v3 at $0.20 per hour of audio (November 2026), billed per second: a 23-minute call costs about 8 cents. Key terms add $0.05 per hour. The summary is a single request to a small OpenAI model.

## Deploying

The repository includes a [`Procfile`](Procfile) and a [`nixpacks.toml`](nixpacks.toml) that run the web app with ffmpeg installed, which is all Railway needs. Set `ELEVENLABS_API_KEY`, `OPENAI_API_KEY` and `SBOBINA_PASSWORD` in the service variables.

## Development

```bash
pip install -e ".[dev]"
pytest              # no network needed; the ffmpeg tests run only if it is installed
ruff check . && ruff format --check .
```

The tests never call the APIs: the engines are replaced by fakes that check what would be sent and what comes back.

```text
src/sbobina/      the package
tests/            unit tests
scripts/macos/    launchers for Finder
docs/             screenshots
```

## License

[MIT](LICENSE)
