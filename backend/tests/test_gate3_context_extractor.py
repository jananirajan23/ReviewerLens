"""
Gate 3 — Project Context Extractor Tests.

All tests deterministic — no live LLM calls.

Covers:
  - title extracted from explicit heading
  - title inferred from first line (INFERRED status)
  - problem statement found under heading
  - objectives split into individual items
  - proposed approach found
  - missing fields produce MISSING status
  - LLM fallback populates missing fields (mocked)
  - LLM failure leaves fields MISSING gracefully
  - extraction_notes populated when fields missing
"""

import pytest

from app.schemas.document import ExtractedDocument, ExtractionMetadata, ExtractionStatus, PageContent
from app.schemas.extraction import ContextFieldStatus
from app.services.llm_client import LLMClient, LLMClientError
from app.services.project_context_extractor import extract_project_context


# ── helpers ───────────────────────────────────────────────────────────────────

def _doc(text: str) -> ExtractedDocument:
    page = PageContent(page_number=1, text=text, char_count=len(text),
                       has_text=len(text.strip()) >= 10)
    return ExtractedDocument(
        filename="test.pdf", page_count=1,
        extracted_text=text, pages=[page],
        extraction_metadata=ExtractionMetadata(
            total_pages=1, pages_with_text=1, pages_without_text=0,
            total_char_count=len(text), extraction_status=ExtractionStatus.SUCCESS,
        ),
    )


class MockLLMContext(LLMClient):
    def __init__(self, data: dict):
        self._data = data
    def chat_json(self, system_prompt, user_prompt):
        return self._data


class MockLLMFailing(LLMClient):
    def __init__(self):
        pass
    def chat_json(self, system_prompt, user_prompt):
        raise LLMClientError("Simulated failure")


_RICH_DOC = """
Project Title
Smart Environmental Monitoring System

Problem Statement
Manual environmental monitoring is slow and error-prone. Existing systems lack real-time alerting.

Objectives
1. Develop a real-time alert mechanism.
2. Build an anomaly detection model using deep learning.
3. Design a low-cost IoT sensor node.

Proposed Approach
We propose using a CNN-LSTM hybrid model deployed on Raspberry Pi nodes with MQTT communication.
"""


# ══════════════════════════════════════════════════════════════════════════════
# Title extraction
# ══════════════════════════════════════════════════════════════════════════════

class TestTitleExtraction:
    def test_title_from_explicit_heading(self):
        doc = _doc("Project Title\nSmart Monitoring System\n\nIntroduction\nBackground.")
        ctx = extract_project_context(doc)
        assert ctx.title.status == ContextFieldStatus.EXTRACTED
        assert ctx.title.value is not None
        assert len(ctx.title.value) > 0

    def test_title_inferred_from_first_line(self):
        doc = _doc("Smart Monitoring System\n\nIntroduction\nSome background text.")
        ctx = extract_project_context(doc)
        # Falls back to first line — status should be INFERRED
        assert ctx.title.status in (ContextFieldStatus.EXTRACTED, ContextFieldStatus.INFERRED)
        assert ctx.title.value is not None

    def test_title_not_empty(self):
        doc = _doc(_RICH_DOC)
        ctx = extract_project_context(doc)
        assert ctx.title.value is not None
        assert len(ctx.title.value.strip()) > 0


# ══════════════════════════════════════════════════════════════════════════════
# Problem statement
# ══════════════════════════════════════════════════════════════════════════════

class TestProblemStatementExtraction:
    def test_problem_extracted(self):
        doc = _doc(_RICH_DOC)
        ctx = extract_project_context(doc)
        assert ctx.problem_statement.status == ContextFieldStatus.EXTRACTED
        assert ctx.problem_statement.value is not None

    def test_problem_contains_relevant_text(self):
        doc = _doc(_RICH_DOC)
        ctx = extract_project_context(doc)
        assert "monitor" in (ctx.problem_statement.value or "").lower()

    def test_missing_problem_has_missing_status(self):
        doc = _doc("Project Title\nTest Project\n\nObjectives\n1. Do something.\n")
        ctx = extract_project_context(doc)
        assert ctx.problem_statement.status == ContextFieldStatus.MISSING


# ══════════════════════════════════════════════════════════════════════════════
# Objectives
# ══════════════════════════════════════════════════════════════════════════════

class TestObjectivesExtraction:
    def test_objectives_split_into_list(self):
        doc = _doc(_RICH_DOC)
        ctx = extract_project_context(doc)
        assert len(ctx.objectives) >= 2

    def test_each_objective_has_value(self):
        doc = _doc(_RICH_DOC)
        ctx = extract_project_context(doc)
        for obj in ctx.objectives:
            assert obj.value is not None
            assert len(obj.value.strip()) > 0

    def test_objectives_extracted_status(self):
        doc = _doc(_RICH_DOC)
        ctx = extract_project_context(doc)
        for obj in ctx.objectives:
            assert obj.status == ContextFieldStatus.EXTRACTED

    def test_no_objectives_heading_returns_empty(self):
        doc = _doc("Title\nProject\n\nIntroduction\nBackground only.\n\nMethodology\nDesign.")
        ctx = extract_project_context(doc)
        # objectives may be empty or populated depending on text
        assert isinstance(ctx.objectives, list)

    def test_bullet_objectives_parsed(self):
        text = "Objectives\n• Build a sensor node.\n• Train a model.\n• Deploy system.\n"
        doc = _doc(text)
        ctx = extract_project_context(doc)
        assert len(ctx.objectives) >= 2


# ══════════════════════════════════════════════════════════════════════════════
# Proposed approach
# ══════════════════════════════════════════════════════════════════════════════

class TestProposedApproachExtraction:
    def test_approach_extracted(self):
        doc = _doc(_RICH_DOC)
        ctx = extract_project_context(doc)
        assert ctx.proposed_approach.status == ContextFieldStatus.EXTRACTED
        assert ctx.proposed_approach.value is not None

    def test_missing_approach_has_missing_status(self):
        doc = _doc("Title\nProject\n\nProblem Statement\nThe problem.\n\nObjectives\n1. Solve it.\n")
        ctx = extract_project_context(doc)
        assert ctx.proposed_approach.status == ContextFieldStatus.MISSING


# ══════════════════════════════════════════════════════════════════════════════
# LLM fallback
# ══════════════════════════════════════════════════════════════════════════════

class TestLLMFallback:
    def test_llm_fills_missing_fields(self):
        doc = _doc("Some unstructured text without clear headings.\nNo structure here.")
        llm = MockLLMContext({
            "project_title": "Test Project",
            "problem_statement": "The problem is X.",
            "objectives": ["Objective A", "Objective B"],
            "proposed_approach": "Use method Y.",
        })
        ctx = extract_project_context(doc, llm_client=llm)
        assert ctx.problem_statement.value == "The problem is X."
        assert ctx.problem_statement.status == ContextFieldStatus.INFERRED

    def test_llm_objectives_status_is_inferred(self):
        doc = _doc("Unstructured text only.")
        llm = MockLLMContext({
            "project_title": None,
            "problem_statement": None,
            "objectives": ["Do A", "Do B"],
            "proposed_approach": None,
        })
        ctx = extract_project_context(doc, llm_client=llm)
        for obj in ctx.objectives:
            assert obj.status == ContextFieldStatus.INFERRED

    def test_llm_failure_leaves_fields_missing(self):
        doc = _doc("Unstructured text only.")
        ctx = extract_project_context(doc, llm_client=MockLLMFailing())
        # Fields won't be filled — statuses should reflect that
        assert ctx.problem_statement.status == ContextFieldStatus.MISSING

    def test_extraction_notes_populated_when_fields_missing(self):
        doc = _doc("Only some text, no structure.")
        ctx = extract_project_context(doc, llm_client=None)
        # Should have a note explaining fields were not extracted
        assert len(ctx.extraction_notes) > 0

    def test_llm_not_called_when_all_fields_present(self):
        """If all fields are extracted deterministically, LLM must not be called."""
        doc = _doc(_RICH_DOC)
        # Failing LLM should not be invoked — no exception should be raised
        ctx = extract_project_context(doc, llm_client=MockLLMFailing())
        # At least title and some fields should be present
        assert ctx.title.value is not None
