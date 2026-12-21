"""User-facing wording for technical failures.

Phase 1 agents put raw exception text into reasons and warnings. It can hold
provider account details and server paths, so it stays in the database for
diagnosis and is replaced here before it reaches a browser.
"""
from __future__ import annotations

import re
from typing import Any

_KNOWN = (
    (re.compile(r"LLM.*(rate.?limit|Error code: 429)", re.I | re.S),
     "The AI service's usage limit was reached. Run this review again later."),
    (re.compile(r"LLM (error during|API call failed)|Error code: \d{3} - ", re.I),
     "The AI service could not complete this check. Run this review again later."),
    (re.compile(r"OCR unavailable|Tesseract", re.I),
     "Text recognition (Tesseract OCR) is not available on the server, so diagrams could not be read."),
    (re.compile(r"^(Agent \d.*?FAILED: )?\w+(Error|Exception|Timeout)\b", re.S),
     "This check stopped because of an unexpected technical problem."),
)
_PREFIX = re.compile(r"^Agent (1|2 AV|2 MA)[^:]*: ")


def public_text(text: str | None) -> str | None:
    if not text:
        return text
    for pattern, message in _KNOWN:
        if pattern.search(text):
            prefix = _PREFIX.match(text)
            return (prefix.group(0) if prefix else "") + message
    return text


def public_payload(value: Any) -> Any:
    """Replace raw provider errors nested in an agent payload. Only strings
    that carry the LLM client's own error marker are touched."""
    if isinstance(value, str):
        return public_text(value) if "LLM API call failed" in value or "Error code: " in value else value
    if isinstance(value, dict):
        return {k: public_payload(v) for k, v in value.items()}
    if isinstance(value, list):
        return [public_payload(v) for v in value]
    return value
