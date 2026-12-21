"""Looking up cited papers for background reviews."""
from __future__ import annotations

import httpx
import pytest

from app.persistence import metadata_lookup
from app.schemas.literature import ReferenceEntry
from app.services import metadata_service

IEEE = ReferenceEntry(index=1, raw_text=(
    'S. Kiranyaz, T. Ince, and M. Gabbouj, "Real-time patient-specific ECG classification by 1-D '
    'convolutional neural networks," IEEE Trans. Biomed. Eng., vol. 63, no. 3, pp. 664-675, 2016.'))
TITLE = "Real-time patient-specific ECG classification by 1-D convolutional neural networks"


@pytest.fixture
def lookup(monkeypatch):
    """Scripted HTTP responses on a clock that does not really wait."""
    class Lookup:
        now, responses, queries = 100.0, [], []

        def monotonic(self):
            return self.now

        def sleep(self, seconds):
            self.now += seconds

        def get(self, url, params=None, **_):
            self.queries.append(params.get("query"))
            status, body = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
            return httpx.Response(status, json=body, request=httpx.Request("GET", url))
    fake = Lookup()
    fake.responses, fake.queries = [], []
    monkeypatch.setattr(metadata_lookup, "time", fake)
    monkeypatch.setattr(metadata_lookup, "_found", {})
    monkeypatch.setattr(metadata_service.httpx, "get", fake.get)
    for name in ("_build_provider", "_build_search_query"):
        monkeypatch.setattr(metadata_service, name, getattr(metadata_service, name))
    metadata_lookup.install(lambda: True)
    return fake


PAPER = {"data": [{"title": TITLE, "year": 2016, "abstract": "ECG.", "authors": [{"name": "S. Kiranyaz"}]}]}


def _retrieve():
    [result] = metadata_service.retrieve_metadata_for_references([IEEE])
    return result.metadata


def test_waits_out_a_refusal_and_searches_by_title(lookup):
    lookup.responses = [(429, {}), (429, {}), (200, PAPER)]
    found = _retrieve()
    assert found.abstract == "ECG." and found.retrieval_source == "semantic_scholar"
    assert set(lookup.queries) == {"Real time patient specific ECG classification by 1 D convolutional neural networks"}
    assert lookup.now >= 106


def test_a_paper_is_looked_up_once(lookup):
    lookup.responses = [(200, PAPER)]
    assert _retrieve() == _retrieve() and len(lookup.queries) == 1


def test_gives_up_in_time_and_reads_the_reference(lookup):
    lookup.responses = [(429, {})]
    found = _retrieve()
    assert lookup.now - 100 <= metadata_lookup.platform_settings.metadata_wait_sec + 5
    assert found.title == TITLE and found.venue == "IEEE Trans. Biomed. Eng"
    assert found.authors == ["S. Kiranyaz", "T. Ince", "M. Gabbouj"] and found.year == 2016
    other = ReferenceEntry(index=2, raw_text='A. Author, "Another quite long title," Venue, 2020.')
    asked = len(lookup.queries)
    provider = metadata_service._build_provider()
    provider._refused = httpx.HTTPStatusError("429", request=None, response=httpx.Response(429))
    assert provider.retrieve(other).title == "Another quite long title" and len(lookup.queries) == asked
    assert found.abstract is None and found.retrieval_source != "semantic_scholar"


def test_phase1_endpoints_keep_their_provider(monkeypatch):
    for name in ("_build_provider", "_build_search_query"):
        monkeypatch.setattr(metadata_service, name, getattr(metadata_service, name))
    metadata_lookup.install(lambda: False)
    assert type(metadata_service._build_provider()) is metadata_service.SemanticScholarProvider
