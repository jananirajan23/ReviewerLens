"""Section detection for background reviews, on realistic page layouts."""
from __future__ import annotations

import asyncio

import fitz
import pytest

from app.persistence import background, sections
from app.review import orchestrator, shared_document
from app.review.agent2_runner import _parse_module_list
from app.schemas.extraction import SectionStatus
from app.services.pdf_ingestion import extract_document

BODY = "Plain sentences that describe the work in enough detail to be useful. " * 5


def _pdf(*items, size=11) -> bytes:
    """Items: ("h", text) heading, ("b", text) bold body-size line,
    ("row", left, right) two cells on one line, "new" page break, else body."""
    document = fitz.open()
    page, y = document.new_page(), 60

    def put(x, text, fontsize=size, font="helv"):
        page.insert_text((x, y), text, fontsize=fontsize, fontname=font)
    for item in items:
        if item == "new" or y > 760:
            page, y = document.new_page(), 60
        if item == "new":
            continue
        if isinstance(item, tuple) and item[0] == "row":
            put(60, item[1], font="hebo")
            put(400, item[2], font="hebo")
        elif isinstance(item, tuple):
            put(60, item[1], 15 if item[0] == "h" else size, "hebo")
        else:
            for start in range(0, len(item), 90):
                put(60, item[start:start + 90])
                y += 14
        y += 22
    return document.tobytes()


def _headings(pdf):
    return [s.headings for s in sections.split_sections(extract_document(pdf, "r.pdf"), pdf)]


def _identify(monkeypatch, name, pdf):
    for attribute in ("extract_document", *sections._IDENTIFIERS):
        monkeypatch.setattr(shared_document, attribute, getattr(shared_document, attribute))
    sections.install(lambda: True)
    return getattr(shared_document, name)(shared_document.extract_document(pdf, "r.pdf"))


NUMBERED = _pdf(("h", "1. Introduction"), BODY, ("h", "2. Literature Survey"), BODY, ("h", "3. System Design"), BODY,
                ("h", "4. Modules"), ("b", "4.1 Login"), BODY, ("b", "4.2 Reports"), BODY, ("h", "5. Conclusion"),
                BODY, ("h", "References"), "[1] A. Author, A title, 2020.", "[2] B. Author, B title, 2021.")


def test_sections_that_share_pages_are_found(monkeypatch):
    modules = _identify(monkeypatch, "identify_modules", NUMBERED)
    assert modules.status == SectionStatus.FOUND
    listed = _parse_module_list(modules.section_text)
    assert [name.split(":")[0] for name in listed] == ["Login", "Reports"]
    assert "describe the work" in listed[0]
    assert "Conclusion" not in modules.section_text


@pytest.mark.parametrize("lines, expected", [
    (["M1: Login", "Checks the user.", "M2: Reports"], ["Login: Checks the user.", "Reports"]),
    (["Module 1: Login", "- reads a form", "- checks it", "Module 2: Reports"],
     ["Login: reads a form checks it", "Reports"]),
    (["4.1 Login", "Runs in 3 steps.", "4.1.1 Input", "4.2 Reports"],
     ["Login: Runs in 3 steps. Input", "Reports"]),
    (["1. Login: checks who the user is.", "2) Reports"], ["Login: checks who the user is.", "Reports"]),
    (["M1 \u00b7 Login", "M2 \u00b7 Reports"], ["Login", "Reports"]),
    (["- Login", "\u2022 Reports"], ["Login", "Reports"]),
    (["-", "Login", "-", "Reports"], ["Login", "Reports"]),
    (["M1: Login", "Checks the user and passes the result to", "M2.", "Maps to: Web", "M2: Reports"],
     ["Login: Checks the user and passes the result to M2. Maps to: Web", "Reports"]),
    ([("b", "Login"), "Checks the user.", ("b", "Reports"), "Shows totals."],
     ["Login: Checks the user.", "Reports: Shows totals."]),
    (["The system has 3 parts that work together."], []),
])
def test_common_module_list_styles_are_understood(monkeypatch, lines, expected):
    pdf = _pdf(("h", "Modules"), *lines, ("h", "Conclusion"), BODY)
    found = _identify(monkeypatch, "identify_modules", pdf)
    assert _parse_module_list(found.section_text) == expected


def test_references_end_the_report_and_are_complete(monkeypatch):
    found = _identify(monkeypatch, "identify_references_section", NUMBERED)
    assert found.section_text.startswith("References")
    assert len(shared_document.parse_reference_entries(found.section_text)) == 2


def test_literature_stops_at_the_next_section(monkeypatch):
    found = _identify(monkeypatch, "identify_literature", NUMBERED)
    assert found.heading_found == "2. Literature Survey" and "System Design" not in found.section_text


def test_a_section_may_span_pages(monkeypatch):
    pdf = _pdf(("h", "2. Literature Survey"), BODY, "new", BODY, ("h", "3. Methodology"), BODY)
    found = _identify(monkeypatch, "identify_literature", pdf)
    assert (found.start_page, found.end_page) == (1, 2)


def test_chapter_headings_and_their_titles_belong_together():
    pdf = _pdf(("h", "CHAPTER 2"), ("h", "LITERATURE SURVEY"), BODY, ("b", "2.1 Related Work"), BODY,
               ("h", "CHAPTER 3"), ("h", "SYSTEM ARCHITECTURE"), BODY)
    assert _headings(pdf) == [["CHAPTER 2", "LITERATURE SURVEY"], ["CHAPTER 3", "SYSTEM ARCHITECTURE"]]


def test_contents_pages_tables_and_lists_are_not_headings():
    pdf = _pdf(("h", "Contents"), ("row", "Literature Survey", "4"), "3. Modules ........ 9", ("b", "References 12"),
               "new", ("h", "Objectives"), "1. Design a login page", "2. Results", BODY,
               ("row", "Modules", "Components"), BODY, ("h", "Modules"), BODY)
    assert ["Modules"] in _headings(pdf) and len([h for h in _headings(pdf) if h == ["Modules"]]) == 1
    assert ["Literature Survey"] not in _headings(pdf)
    assert ["1. Design a login page"] not in _headings(pdf)


def test_reports_without_recognisable_headings_keep_the_original_behaviour(monkeypatch):
    pdf = _pdf(BODY, BODY)
    assert _identify(monkeypatch, "identify_modules", pdf).status == SectionStatus.NOT_FOUND


def test_a_splitting_error_falls_back(monkeypatch):
    monkeypatch.setattr(sections, "split_sections", lambda *_: 1 / 0)
    pdf = _pdf(("h", "Modules"), BODY)
    assert _identify(monkeypatch, "identify_modules", pdf).status == SectionStatus.FOUND


@pytest.mark.parametrize("in_background", [True, False])
def test_only_background_reviews_are_changed(monkeypatch, in_background):
    for attribute in ("extract_document", *sections._IDENTIFIERS):
        monkeypatch.setattr(shared_document, attribute, getattr(shared_document, attribute))
    monkeypatch.setattr(orchestrator, "build_clients_for_run", orchestrator.build_clients_for_run)

    async def fake_run_review():
        def build():
            return shared_document.identify_modules(shared_document.extract_document(NUMBERED, "r.pdf"))
        return await asyncio.to_thread(build)
    monkeypatch.setattr(orchestrator, "run_review", fake_run_review)

    async def go():
        result = await background.run_review()
        return result if in_background else await orchestrator.run_review()
    expected = SectionStatus.FOUND if in_background else SectionStatus.NOT_FOUND
    assert asyncio.run(go()).status == expected
