"""Appel LLM (Groq, API compatible OpenAI). Renvoie None si désactivé ou en cas d'échec.

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""
import json
import logging
import os

import httpx
from dotenv import load_dotenv

load_dotenv()  # ne remplace pas une variable déjà définie

log = logging.getLogger(__name__)
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def llm_enabled() -> bool:
    return os.getenv("LLM_BACKEND", "rules").lower() == "groq" and bool(os.getenv("GROQ_API_KEY"))


def chat_json(system: str, user: str, timeout: float = 20.0):
    """Demande une réponse JSON au LLM. None si désactivé ou si l'appel échoue."""
    if not llm_enabled():
        return None
    try:
        r = httpx.post(
            GROQ_URL,
            headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
            json={
                "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0,
                "max_tokens": 1000,
                "response_format": {"type": "json_object"},
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return json.loads(r.json()["choices"][0]["message"]["content"])
    except Exception as exc:  # repli sur les règles, mais on le signale
        log.warning("LLM indisponible, repli sur les règles : %s", exc)
        return None
