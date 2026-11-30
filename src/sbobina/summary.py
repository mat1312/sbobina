"""Meeting notes from a transcript: summary, key points, action items."""

from __future__ import annotations

from pydantic import BaseModel, Field

from sbobina.config import Settings

SYSTEM_PROMPT = """\
Sei un assistente che scrive il resoconto di call e riunioni a partire dalla trascrizione.

Restituisci:
- summary: di cosa si è parlato e cosa si è deciso, in 2-4 frasi;
- key_points: i punti principali, uno per voce, nell'ordine in cui sono emersi;
- action_items: le cose da fare emerse dalla call, con chi le fa e la scadenza quando \
sono state dette. Lista vuota se non ce ne sono.

Usa solo quello che c'è nella trascrizione: non aggiungere nomi, cifre o date che non \
sono stati detti. I parlanti sono etichettati "Speaker 1", "Speaker 2": se dal \
contenuto si capisce chi sono, puoi usare il nome, altrimenti lascia l'etichetta.
Scrivi nella lingua della trascrizione."""


class MeetingSummary(BaseModel):
    summary: str = Field(description="What was discussed and decided, in 2-4 sentences.")
    key_points: list[str] = Field(description="Main points, in the order they came up.")
    action_items: list[str] = Field(description="Things to do, with owner and deadline if said.")


class SummaryError(RuntimeError):
    """The model did not return a usable summary."""


def summarize(text: str, settings: Settings) -> MeetingSummary:
    if not settings.openai_api_key:
        raise SummaryError("Per il riepilogo serve OPENAI_API_KEY.")
    if not text.strip():
        raise SummaryError("La trascrizione è vuota.")

    from openai import OpenAI

    client = OpenAI(api_key=settings.openai_api_key, max_retries=3)
    completion = client.chat.completions.parse(
        model=settings.summary_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        response_format=MeetingSummary,
    )

    message = completion.choices[0].message
    if message.parsed is None:
        raise SummaryError(message.refusal or "Il modello non ha restituito un riepilogo.")
    return message.parsed
