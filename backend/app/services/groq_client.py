from __future__ import annotations

import os
from typing import Optional, Tuple

import requests

from app.utils.logging import get_logger

log = get_logger(__name__)


class GroqClient:
    """
    Groq provides an OpenAI-compatible API surface.
    We keep this as a small wrapper so it can be swapped easily.
    """

    def __init__(self) -> None:
        self.api_key = os.getenv("GROQ_API_KEY", "").strip()
        # Default to a currently-supported Groq model. Override via GROQ_MODEL in .env.
        self.model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
        self.base_url = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")

        if not self.api_key:
            raise ValueError("GROQ_API_KEY is missing. Add it to your .env file.")

    def chat_json(self, system: str, user: str, timeout_s: int = 60) -> Tuple[str, Optional[str]]:
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
        }

        resp = requests.post(url, headers=headers, json=body, timeout=timeout_s)
        if resp.status_code >= 400:
            log.error("Groq error %s: %s", resp.status_code, resp.text[:1000])
            raise ValueError(f"Groq API error {resp.status_code}: {resp.text}")

        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        model = data.get("model") or self.model
        return content, model

