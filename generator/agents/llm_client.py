"""Client HTTP partagé pour Ollama (défaut) et Groq (optionnel)."""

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

DEFAULT_PROVIDER = "ollama"
DEFAULT_OLLAMA_URL = "http://10.25.13.97:11435"
DEFAULT_OLLAMA_MODEL = "llama3.2:latest"

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


@dataclass
class LLMResponse:
    """Résultat d'un appel LLM avec métriques d'usage et latence."""

    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_s: float


def get_llm_config(model_override: str | None = None, provider_override: str | None = None) -> dict[str, str]:
    """Retourne la configuration du fournisseur actif (`ollama` ou `groq`)."""
    load_dotenv(ROOT_DIR / ".env", override=True)
    provider = (provider_override or os.getenv("LLM_PROVIDER", DEFAULT_PROVIDER)).strip().lower() or DEFAULT_PROVIDER

    if provider == "groq":
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if not api_key or api_key == "gsk_CHANGE_ME":
            raise RuntimeError(
                "GROQ_API_KEY manquante ou non configurée. "
                "Renseignez GROQ_API_KEY dans .env ou passez LLM_PROVIDER=ollama."
            )
        model = (model_override or os.getenv("GROQ_MODEL") or DEFAULT_GROQ_MODEL).strip()
        return {"provider": "groq", "url": GROQ_API_URL, "model": model, "api_key": api_key}

    base_url = (os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_URL).strip().rstrip("/")
    model = (model_override or os.getenv("OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL).strip()
    return {"provider": "ollama", "url": base_url, "model": model}


def list_ollama_models(base_url: str | None = None) -> dict[str, Any]:
    """Interroge `/api/tags` d'Ollama sans passer par les proxys système."""
    url = (base_url or os.getenv("OLLAMA_BASE_URL") or DEFAULT_OLLAMA_URL).strip().rstrip("/")
    session = requests.Session()
    session.trust_env = False
    try:
        resp = session.get(f"{url}/api/tags", timeout=4)
        if not resp.ok:
            return {"ok": False, "url": url, "models": [], "error": f"HTTP {resp.status_code}"}
        models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
        return {"ok": True, "url": url, "models": models}
    except requests.RequestException as exc:
        return {"ok": False, "url": url, "models": [], "error": str(exc)}


def _call_ollama(
    cfg: dict[str, str],
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float,
    json_mode: bool,
    max_retries: int,
    timeout_s: int,
) -> LLMResponse:
    session = requests.Session()
    session.trust_env = False  # Évite qu'un proxy HTTP local ne bloque l'IP LAN/localhost

    payload: dict[str, Any] = {
        "model": cfg["model"],
        "stream": False,
        "options": {"temperature": temperature},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if json_mode:
        payload["format"] = "json"

    endpoint = f"{cfg['url']}/api/chat"
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        t0 = time.perf_counter()
        try:
            resp = session.post(endpoint, json=payload, timeout=timeout_s)
            latency_s = round(time.perf_counter() - t0, 3)

            if resp.status_code in (500, 502, 503, 504) and attempt < max_retries:
                time.sleep(min(2**attempt, 8))
                continue

            if not resp.ok:
                raise RuntimeError(f"Ollama API error {resp.status_code}: {resp.text[:500]}")

            data = resp.json()
            content = data["message"]["content"]
            prompt_tokens = int(data.get("prompt_eval_count", 0))
            completion_tokens = int(data.get("eval_count", 0))
            return LLMResponse(
                content=content,
                model=data.get("model", cfg["model"]),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
                latency_s=latency_s,
            )
        except (requests.RequestException, KeyError, ValueError) as exc:
            last_err = exc
            if attempt < max_retries:
                time.sleep(min(2**attempt, 8))
            else:
                raise RuntimeError(
                    f"Échec appel Ollama ({endpoint}) après {max_retries} tentatives: {exc}"
                ) from exc

    raise RuntimeError(f"Échec appel Ollama: {last_err}")


def _call_groq_http(
    cfg: dict[str, str],
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float,
    json_mode: bool,
    max_retries: int,
    timeout_s: int,
) -> LLMResponse:
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": cfg["model"],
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
            resp = requests.post(cfg["url"], headers=headers, json=payload, timeout=timeout_s)
            latency_s = round(time.perf_counter() - t0, 3)

            if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(min(2**attempt, 12))
                continue

            if not resp.ok:
                raise RuntimeError(f"Groq API error {resp.status_code}: {resp.text[:500]}")

            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            return LLMResponse(
                content=content,
                model=data.get("model", cfg["model"]),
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


def call_llm(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
    provider: str | None = None,
    temperature: float = 0.2,
    json_mode: bool = False,
    max_retries: int = 3,
    timeout_s: int = 180,
) -> LLMResponse:
    """Appelle le fournisseur LLM configuré (`ollama` par défaut ou `groq`)."""
    cfg = get_llm_config(model, provider_override=provider)
    if cfg["provider"] == "groq":
        return _call_groq_http(
            cfg,
            system_prompt,
            user_prompt,
            temperature=temperature,
            json_mode=json_mode,
            max_retries=max_retries,
            timeout_s=timeout_s,
        )
    return _call_ollama(
        cfg,
        system_prompt,
        user_prompt,
        temperature=temperature,
        json_mode=json_mode,
        max_retries=max_retries,
        timeout_s=timeout_s,
    )


# Alias conservé pour compatibilité ascendante avec les agents existants
call_groq = call_llm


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
