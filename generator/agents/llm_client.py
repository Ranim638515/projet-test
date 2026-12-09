"""Client HTTP partagé pour l'API Groq (Chat Completions compatible OpenAI)."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")
load_dotenv(ROOT_DIR / ".env.local")

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"


@dataclass
class LLMResponse:
    """Résultat d'un appel Groq avec métriques d'usage et latence."""

    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_s: float


def get_groq_config(model_override: str | None = None) -> tuple[str, str]:
    """Retourne (api_key, model) depuis l'environnement."""
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "gsk_CHANGE_ME":
        raise RuntimeError(
            "GROQ_API_KEY manquante ou non configurée. "
            "Copiez .env.example vers .env et renseignez votre clé Groq."
        )
    model = (model_override or os.getenv("GROQ_MODEL") or DEFAULT_GROQ_MODEL).strip()
    return api_key, model


def call_groq(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
    temperature: float = 0.2,
    json_mode: bool = False,
    max_retries: int = 3,
    timeout_s: int = 90,
) -> LLMResponse:
    """Appelle Groq Chat Completions avec gestion des retries sur 429/5xx."""
    api_key, resolved_model = get_groq_config(model)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": resolved_model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        t0 = time.perf_counter()
        try:
            resp = requests.post(GROQ_API_URL, headers=headers, json=payload, timeout=timeout_s)
            latency_s = round(time.perf_counter() - t0, 3)

            if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                wait_s = min(2**attempt, 12)
                time.sleep(wait_s)
                continue

            if not resp.ok:
                raise RuntimeError(f"Groq API error {resp.status_code}: {resp.text[:500]}")

            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            return LLMResponse(
                content=content,
                model=data.get("model", resolved_model),
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
                total_tokens=int(usage.get("total_tokens", 0)),
                latency_s=latency_s,
            )
        except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
            last_err = exc
            if attempt < max_retries:
                time.sleep(min(2**attempt, 8))
            else:
                raise RuntimeError(f"Échec appel Groq après {max_retries} tentatives: {exc}") from exc

    raise RuntimeError(f"Échec appel Groq: {last_err}")


def extract_ts_code(raw_text: str) -> str:
    """Extrait le code TypeScript depuis un bloc Markdown ```ts/typescript```."""
    match = re.search(r"```(?:typescript|ts)?\s*\n(.*?)```", raw_text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip() + "\n"
    return raw_text.strip() + "\n"


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse un objet JSON même s'il est entouré de balises Markdown."""
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*\n(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    return json.loads(cleaned)
