"""Asking Gemini for a JSON answer (meal photos, journal entries), with retries and a fallback model."""

import logging
import time

import httpx

from app.config import settings

logger = logging.getLogger("life_rpg")

# Google says "high demand" (503) or times out now and then on the free tier; those pass in seconds
BUSY = {500, 502, 503, 504}
CALL_TIMEOUT = 30
RETRY_WAIT = 2  # seconds before asking the same model again
TIME_BUDGET = 75  # the phone app waits 90 s for the whole request


def _ask(model: str, parts: list[dict], schema: dict, temperature: float) -> httpx.Response:
    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema, "temperature": temperature},
    }
    return httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": settings.gemini_api_key},
        json=body,
        timeout=CALL_TIMEOUT,
    )


def ask_models(parts: list[dict], schema: dict, temperature: float = 0.2) -> httpx.Response | None:
    """The first good answer. Each model gets a second try when it's busy; a used-up daily limit (429)
    or a second busy answer moves on to the next model. None when every try timed out."""
    started = time.monotonic()
    response = None
    for model in (settings.gemini_model, settings.gemini_fallback_model):
        for attempt in range(2):
            if time.monotonic() - started > TIME_BUDGET - CALL_TIMEOUT:
                return response
            try:
                response = _ask(model, parts, schema, temperature)
            except httpx.TransportError as e:  # timeouts and dropped connections
                logger.warning("Gemini %s: %s", model, e)
                break  # a slow model stays slow for a while; try the next one
            else:
                if response.status_code not in BUSY:
                    if response.status_code == 429:
                        logger.warning("Gemini %s: daily limit (429)", model)
                        break  # the limit won't lift in seconds; try the next model
                    return response
                logger.warning("Gemini %s busy (%s): %s", model, response.status_code, response.text[:200])
            if attempt == 0:
                time.sleep(RETRY_WAIT)
    return response
