"""Paper metadata for background reviews.

Semantic Scholar often refuses requests made without an API key, and the
Phase 1 provider then gives up at once and reads little from a reference with
a quoted (IEEE style) title. This provider waits and retries, searches by the
title alone, and takes title, authors and venue from the reference otherwise.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Callable

import httpx

from app.auth.settings import platform_settings
from app.review.concurrency import is_shutting_down
from app.schemas.literature import ReferenceEntry
from app.services import metadata_service
from app.services.metadata_service import SemanticScholarProvider

logger = logging.getLogger(__name__)

SPACING_SEC = 1.1
_QUOTED = re.compile(r"^(?P<authors>.*?)[\"\u201c](?P<title>[^\"\u201c\u201d]{10,}?),?[\"\u201d]\s*(?P<rest>.*)$", re.S)
_found: dict[str, object] = {}  # title -> metadata, so a revised report is not looked up again


def _quoted_title(text: str) -> str | None:
    match = _QUOTED.match(text)
    return " ".join(match["title"].split()).rstrip(".,") if match else None


class PatientProvider(SemanticScholarProvider):
    def __init__(self) -> None:
        super().__init__()
        self._deadline = time.monotonic() + platform_settings.metadata_wait_sec
        self._next_call = 0.0
        self._refused: httpx.HTTPStatusError | None = None

    def _patiently(self, call: Callable, argument: str):
        if self._refused:  # do not keep asking a service that is turning us away
            raise self._refused
        delay = 2.0
        while True:
            time.sleep(max(0.0, self._next_call - time.monotonic()))
            try:
                return call(argument)
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                header = error.response.headers.get("retry-after", "")
                wait = max(delay, float(header)) if header.isdigit() else delay
                if status != 429 and status < 500:
                    raise
                if is_shutting_down() or time.monotonic() + wait > self._deadline:
                    self._refused = error
                    raise
                time.sleep(wait)
                delay = min(delay * 2, 16.0)
            finally:
                self._next_call = time.monotonic() + SPACING_SEC

    def _retrieve_by_doi(self, doi: str):
        return self._patiently(super()._retrieve_by_doi, doi)

    def _retrieve_by_search(self, raw_text: str):
        return self._patiently(super()._retrieve_by_search, raw_text)

    def retrieve(self, reference: ReferenceEntry):
        title = _quoted_title(reference.raw_text)
        if title and title.lower() in _found:
            return _found[title.lower()]
        result = super().retrieve(reference)
        if title and result.retrieval_source == "semantic_scholar":
            if len(_found) > 2000:
                _found.clear()
            _found[title.lower()] = result
        elif title:
            result = result.model_copy(update=_from_reference(reference.raw_text))
        return result


def _from_reference(text: str) -> dict:
    match = _QUOTED.match(text)
    authors = [a.strip() for a in re.split(r",\s*(?:and\s+)?|\s+and\s+", match["authors"]) if a.strip()]
    venue = re.split(r",\s*(?:vol\.|no\.|pp?\.|(?:19|20)\d{2})", " ".join(match["rest"].split()))[0]
    return {"title": _quoted_title(text), "authors": authors or None, "venue": venue.strip(" ,.") or None}


_is_active: Callable[[], bool] = lambda: False


def install(active: Callable[[], bool]) -> None:
    """Look papers up patiently whenever ``active()``."""
    global _is_active
    _is_active = active
    build, query = metadata_service._build_provider, metadata_service._build_search_query
    if getattr(build, "_is_patient", False):
        return

    def _build_provider():
        provider = build()
        return PatientProvider() if _is_active() and type(provider) is SemanticScholarProvider else provider
    _build_provider._is_patient = True

    def _build_search_query(raw_text: str) -> str:
        title = _quoted_title(raw_text) if _is_active() else None
        return re.sub(r"[^\w\s]", " ", title) if title else query(raw_text)
    metadata_service._build_provider = _build_provider
    metadata_service._build_search_query = _build_search_query
