"""
LLM Client Abstraction — ReviewerLens Gate 2.

Responsibility
──────────────
Provide a thin, provider-agnostic interface for making LLM calls.
All analysis services call this module rather than importing groq directly.
Swapping the LLM provider requires only changing settings — no service code
changes needed.

Design decisions
────────────────
* The Groq Python SDK is used to access Groq's LPU inference API.
  Groq provides OpenAI-compatible endpoints with ultra-fast inference speeds.
  This was chosen because:
    - Fast inference is critical for user-facing analysis tasks.
    - The Groq API is OpenAI-compatible, making future migrations easier.
    - It avoids pulling in a heavy framework (LangChain, LlamaIndex).

* temperature is set to 0.0 by default to maximise determinism.
  Analysis tasks should not be creative — they should be consistent.

* All LLM calls request structured JSON output by specifying
  response_format={"type": "json_object"} so downstream parsers
  don't have to strip markdown fences.

* The client is a simple class rather than a module-level function
  so it can be easily replaced with a mock in tests.

* LLM failures raise LLMClientError — callers must handle it.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from groq import Groq
from groq import GroqError

from app.core.config import settings

logger = logging.getLogger(__name__)


class LLMClientError(Exception):
    """Raised when an LLM call fails or returns unparseable output."""


class LLMClient:
    """
    Thin wrapper around the Groq chat completions API.

    Usage
    ─────
        client = LLMClient()
        result_dict = client.chat_json(system_prompt, user_prompt)
    """

    def __init__(self) -> None:
        api_key = settings.llm_api_key or "no-key"
        self._client = Groq(
            api_key=api_key,
        )
        self._model = settings.llm_model
        self._temperature = settings.llm_temperature
        self._max_tokens = settings.llm_max_tokens

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """
        Send a chat completion request and return the parsed JSON response.

        Parameters
        ----------
        system_prompt : str
            Instructions for the model (role, rules, output format).
        user_prompt : str
            The actual analysis task.

        Returns
        -------
        dict
            Parsed JSON from the model's response content.

        Raises
        ------
        LLMClientError
            If the API call fails or the response is not valid JSON.
        """
        logger.debug(
            "LLM call — model=%s  system=%d chars  user=%d chars",
            self._model,
            len(system_prompt),
            len(user_prompt),
        )
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
        except GroqError as exc:
            raise LLMClientError(f"LLM API call failed: {exc}") from exc

        raw_content = response.choices[0].message.content or ""
        logger.debug("LLM response: %d chars", len(raw_content))

        try:
            return json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise LLMClientError(
                f"LLM returned non-JSON content: {raw_content[:200]}"
            ) from exc
