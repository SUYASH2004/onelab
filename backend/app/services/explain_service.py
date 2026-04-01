from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from dotenv import find_dotenv, load_dotenv

from app.models.schemas import ExplainResponse, ExplainedIssue
from app.services.groq_client import GroqClient
from app.utils.logging import get_logger

log = get_logger(__name__)


def _safe_json(obj: Any, max_items: int = 50) -> Any:
    """
    Trim large payloads before sending to the LLM (keeps system responsive).
    Deterministic reconciliation is the source of truth; LLM is explanation-only.
    """
    if isinstance(obj, list):
        return [_safe_json(x, max_items=max_items) for x in obj[:max_items]]
    if isinstance(obj, dict):
        return {k: _safe_json(v, max_items=max_items) for k, v in obj.items()}
    return obj


def explain_mismatches(
    unmatched_txns: List[Dict[str, Any]],
    unmatched_settlements: List[Dict[str, Any]],
) -> ExplainResponse:
    # Load GROQ_API_KEY from .env in cwd or any parent dir.
    load_dotenv(find_dotenv(usecwd=True))

    client = GroqClient()
    payload = {
        "unmatched_transactions": _safe_json(unmatched_txns),
        "unmatched_settlements": _safe_json(unmatched_settlements),
        "notes": {
            "categories": ["timing", "duplicate", "rounding", "refund", "missing_settlement", "missing_transaction", "batch_settlement", "other"],
            "important": "Do not propose probabilistic matching. Only explain likely deterministic reasons based on the provided records and flags.",
        },
    }

    system = (
        "You are an expert payments reconciliation analyst. "
        "You only explain mismatches; you do not perform matching. "
        "Return STRICT JSON only (no markdown)."
    )

    user = (
        "Analyze the following unmatched records from a deterministic reconciliation engine.\n"
        "Use any provided `_flags` fields as strong signals.\n\n"
        "Return JSON with this schema:\n"
        "{\n"
        '  "issues": [\n'
        "    {\n"
        '      "category": "timing|duplicate|rounding|refund|missing_settlement|missing_transaction|batch_settlement|other",\n'
        '      "severity": "info|warning|critical",\n'
        '      "description": "human readable explanation",\n'
        '      "examples": [ { ... up to 3 records ... } ]\n'
        "    }\n"
        "  ],\n"
        '  "narrative": "short paragraph summary"\n'
        "}\n\n"
        f"INPUT_JSON:\n{json.dumps(payload, default=str)}"
    )

    content, model = client.chat_json(system=system, user=user)
    parsed = _parse_explain_json(content)

    return ExplainResponse(
        issues=[ExplainedIssue(**iss) for iss in parsed.get("issues", [])],
        narrative=str(parsed.get("narrative", "")).strip(),
        model=model,
        generated_at=datetime.now(timezone.utc),
    )


def _extract_json(text: str) -> Optional[str]:
    text = text.strip()
    if text.startswith("{") and text.endswith("}"):
        return text
    # common: JSON wrapped in ```json ... ```
    fence = "```"
    if fence in text:
        parts = text.split(fence)
        for p in parts:
            p2 = p.strip()
            if p2.startswith("{") and p2.endswith("}"):
                return p2
    # best-effort: find first/last brace
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return None


def _parse_explain_json(text: str) -> Dict[str, Any]:
    js = _extract_json(text)
    if not js:
        log.warning("Groq returned non-JSON; falling back to generic explanation")
        return {
            "issues": [
                {
                    "category": "other",
                    "severity": "warning",
                    "description": "LLM response was not valid JSON; check GROQ configuration and try again.",
                    "examples": [],
                }
            ],
            "narrative": text[:1000],
        }
    try:
        return json.loads(js)
    except json.JSONDecodeError:
        log.warning("Groq returned invalid JSON; falling back to generic explanation")
        return {
            "issues": [
                {
                    "category": "other",
                    "severity": "warning",
                    "description": "LLM response could not be parsed as JSON; check GROQ configuration and try again.",
                    "examples": [],
                }
            ],
            "narrative": text[:1000],
        }

