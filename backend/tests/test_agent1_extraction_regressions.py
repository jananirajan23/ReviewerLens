"""
Agent 1 extraction bug-fix regression tests.

Covers two reported defects in the PDF-first Agent 1 pipeline
(app/services/project_context_extractor.py, app/api/agent1.py):

  1. Objective extraction — a single objective wrapped across multiple
     PDF text lines was being split into several separate "objectives".
  2. Reference extraction — reference-list entries were being merged or
     mis-split because splitting relied on blank lines between entries,
     which real PDF text extraction rarely produces.

Two kinds of coverage:

  * TestSampleReportEndToEnd — runs the real pipeline stages against the
    actual user-supplied sample PDF (tests/fixtures/literature_survey_test_report.pdf)
    end to end: PDF bytes -> extraction -> objectives -> references ->
    citations -> reference mapping. This is the exact scenario reported
    as broken.

  * TestObjectiveWrapMerging / TestReferenceMarkerSplitting — synthetic,
    structure-based fixtures (numbered/lettered/roman/bulleted lists,
    wrapped lines, blank-line-separated paragraphs) proving the fix is a
    general document-structure solution, not something tailored to the
    sample PDF's specific wording.
"""
from __future__ import annotations

import pytest

from app.api.agent1 import _extract_references
from app.services.citation_extractor import extract_citations
from app.services.pdf_ingestion import extract_document
from app.services.project_context_extractor import _extract_objectives
from app.services.reference_mapper import map_references
from app.services.section_identifier import identify_literature_section


# ══════════════════════════════════════════════════════════════════════════════
# END-TO-END — REAL SAMPLE PDF
# ══════════════════════════════════════════════════════════════════════════════

class TestSampleReportEndToEnd:
    """
    Reproduces the exact bug report against the real sample PDF.  Expected
    counts/authors below are read directly off the document's own
    Objectives and References sections — not invented.
    """

    @pytest.fixture(scope="class")
    def doc(self, sample_literature_pdf_bytes):
        return extract_document(sample_literature_pdf_bytes, "literature_survey_test_report.pdf")

    # ── Objectives ───────────────────────────────────────────────────────────

    def test_objective_count_matches_document(self, doc):
        """The document lists exactly 5 numbered objectives."""
        objectives = _extract_objectives(doc.extracted_text)
        assert len(objectives) == 5

    def test_wrapped_objective_is_not_split(self, doc):
        """
        Objective 1 wraps across two PDF lines ("...and identify" /
        "their strengths and limitations."). It must come back as one
        complete sentence, not two fragments.
        """
        objectives = _extract_objectives(doc.extracted_text)
        values = [o.value for o in objectives]
        assert any(
            v is not None
            and "identify their strengths and limitations" in v
            for v in values
        ), values

    def test_no_objective_is_a_bare_line_fragment(self, doc):
        """
        Regression guard: none of the wrapped continuation lines should
        appear as their own standalone objective (the old bug produced
        entries like "their strengths and limitations." on its own).
        """
        objectives = _extract_objectives(doc.extracted_text)
        values = [o.value or "" for o in objectives]
        assert not any(v.strip().startswith("their strengths") for v in values)
        assert not any(v.strip().startswith("propagation-based metadata") for v in values)

    def test_every_objective_starts_with_capital_to(self, doc):
        """Each of the 5 real objectives begins 'To ...' — a stronger
        content check that only holds if wrapping merged correctly."""
        objectives = _extract_objectives(doc.extracted_text)
        for o in objectives:
            assert (o.value or "").startswith("To ")

    # ── References ───────────────────────────────────────────────────────────

    def test_reference_count_matches_document(self, doc):
        """The document's References section lists exactly 12 entries."""
        refs = _extract_references(doc.extracted_text)
        assert len(refs) == 12

    def test_reference_indices_are_sequential_and_correct(self, doc):
        refs = _extract_references(doc.extracted_text)
        assert [r.index for r in refs] == list(range(1, 13))

    @pytest.mark.parametrize(
        "index,expected_surname",
        [
            (1, "Wang"),
            (2, "Shu"),
            (3, "Ruchansky"),
            (4, "Ma"),
            (5, "Yang"),
            (6, "Popat"),
            (8, "Karimi"),
            (9, "Kaliyar"),
            (10, "Zhou"),
            (11, "Bahad"),
            (12, "Zhang"),
        ],
    )
    def test_reference_content_matches_its_index(self, doc, index, expected_surname):
        """
        Regression guard for the old bug where multiple references were
        merged into one blob per page, so e.g. index 2 actually held
        reference [4]'s text.
        """
        refs = _extract_references(doc.extracted_text)
        entry = next(r for r in refs if r.index == index)
        assert expected_surname in entry.raw_text

    def test_no_reference_entry_contains_another_entrys_author(self, doc):
        """
        Entries must not bleed into each other: reference [1] (Wang) must
        not also contain reference [2]'s author (Shu).
        """
        refs = _extract_references(doc.extracted_text)
        ref1 = next(r for r in refs if r.index == 1)
        assert "Shu, K." not in ref1.raw_text

    # ── Citation → reference mapping ────────────────────────────────────────

    def test_all_citations_map_to_a_reference(self, doc):
        section = identify_literature_section(doc, llm_client=None)
        literature_text = section.section_text or doc.extracted_text
        refs = _extract_references(doc.extracted_text)

        citations = extract_citations(literature_text)
        mapping = map_references(citations, refs)

        assert citations.total_found > 0
        assert mapping.total_unmatched_citations == 0
        assert mapping.total_uncited == 0

    def test_citation_maps_to_the_correct_reference_content(self, doc):
        """
        Regression guard for the old bug where citation [4] resolved to
        whatever blob happened to sit at reference-list position 2 (which
        was actually reference [4]'s neighbour). [4] must map to the
        entry whose text is reference 4 (Ma et al.).
        """
        section = identify_literature_section(doc, llm_client=None)
        literature_text = section.section_text or doc.extracted_text
        refs = _extract_references(doc.extracted_text)

        citations = extract_citations(literature_text)
        mapping = map_references(citations, refs)

        four = next(m for m in mapping.mapped if m.citation_raw == "[4]")
        assert four.status.value == "matched"
        assert four.reference_index == 4
        assert "Ma, J." in (four.reference_raw_text or "")


# ══════════════════════════════════════════════════════════════════════════════
# OBJECTIVE WRAP-MERGING — SYNTHETIC, STRUCTURE-BASED FIXTURES
# ══════════════════════════════════════════════════════════════════════════════

def _objectives_block(body: str) -> str:
    """Wrap a raw objectives block with a heading and a following section,
    matching how `_by_headings` locates and bounds the block."""
    return f"Objectives\n{body}\n\nProposed Approach\nSomething else entirely.\n"


class TestObjectiveWrapMerging:
    """
    SYNTHETIC FIXTURES — none of this text is copied from the sample PDF.
    Proves the fix is a general, marker-driven merge rule.
    """

    def test_numbered_objectives_with_wrapped_lines_merge(self):
        text = _objectives_block(
            "1. Design a system that ingests sensor readings\n"
            "and normalises them into a common schema.\n"
            "2. Build a dashboard that visualises anomalies\n"
            "in near real time for operators.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 2
        assert objectives[0].value == (
            "Design a system that ingests sensor readings and normalises "
            "them into a common schema."
        )
        assert objectives[1].value == (
            "Build a dashboard that visualises anomalies in near real "
            "time for operators."
        )

    def test_three_line_wrap_merges_into_one_objective(self):
        text = _objectives_block(
            "1. Evaluate several candidate models across a range of\n"
            "datasets that vary in size, domain, and label\n"
            "quality to determine robustness.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 1
        assert objectives[0].value == (
            "Evaluate several candidate models across a range of "
            "datasets that vary in size, domain, and label "
            "quality to determine robustness."
        )

    def test_lettered_markers_merge_wrapped_lines(self):
        text = _objectives_block(
            "a. Investigate existing techniques for the target\n"
            "problem domain.\n"
            "b. Propose an improved technique.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 2
        assert "existing techniques for the target problem domain" in objectives[0].value

    def test_roman_numeral_markers_merge_wrapped_lines(self):
        text = _objectives_block(
            "i) Survey the current state of the art in the\n"
            "relevant subfield.\n"
            "ii) Identify open challenges that remain unsolved.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 2
        assert "current state of the art in the relevant subfield" in objectives[0].value

    def test_bullet_markers_merge_wrapped_lines(self):
        text = _objectives_block(
            "• Reduce false-positive alerts generated by the\n"
            "existing rule-based detector.\n"
            "• Maintain recall above the current baseline.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 2
        assert "false-positive alerts generated by the existing rule-based detector" in objectives[0].value

    def test_mixed_single_and_wrapped_objectives(self):
        text = _objectives_block(
            "1. Short single-line objective.\n"
            "2. A longer objective that happens to wrap across\n"
            "two separate lines of extracted text.\n"
            "3. Another short one.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 3
        assert objectives[0].value == "Short single-line objective."
        assert objectives[1].value == (
            "A longer objective that happens to wrap across "
            "two separate lines of extracted text."
        )
        assert objectives[2].value == "Another short one."

    def test_five_genuinely_distinct_objectives_stay_separate(self):
        """Multiple genuine objectives must not be accidentally merged
        together — only wrapped continuation lines should merge."""
        text = _objectives_block(
            "1. First distinct objective statement.\n"
            "2. Second distinct objective statement.\n"
            "3. Third distinct objective statement.\n"
            "4. Fourth distinct objective statement.\n"
            "5. Fifth distinct objective statement.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 5

    def test_unmarked_paragraphs_separated_by_blank_lines_stay_separate(self):
        """When objectives are plain paragraphs with no list marker at
        all, blank lines are the fallback boundary — each paragraph
        (wrapped lines included) becomes one objective."""
        text = _objectives_block(
            "Improve detection accuracy across a wide range of\n"
            "input conditions.\n"
            "\n"
            "Reduce the computational cost of inference so the\n"
            "system runs on edge devices.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 2
        assert objectives[0].value == (
            "Improve detection accuracy across a wide range of input conditions."
        )
        assert objectives[1].value == (
            "Reduce the computational cost of inference so the system "
            "runs on edge devices."
        )

    def test_single_unmarked_paragraph_without_blank_lines_is_one_objective(self):
        """No markers and no blank-line boundary — nothing here tells us
        where one objective ends and another begins, so this is kept as
        a single objective rather than guessing via sentence-splitting."""
        text = _objectives_block(
            "Build a robust classification pipeline that can be\n"
            "retrained easily as new data becomes available.\n"
        )
        objectives = _extract_objectives(text)
        assert len(objectives) == 1


# ══════════════════════════════════════════════════════════════════════════════
# REFERENCE MARKER SPLITTING — SYNTHETIC, STRUCTURE-BASED FIXTURES
# ══════════════════════════════════════════════════════════════════════════════

class TestReferenceMarkerSplitting:
    """
    SYNTHETIC FIXTURES — reference lists with wrapped entries and NO
    blank lines between them, which is what real PDF text extraction
    actually produces (the scenario the old blank-line-only splitter
    could not handle).
    """

    def test_bracket_numbered_wrapped_references_no_blank_lines(self):
        text = (
            "References\n"
            "[1] Alpha, A., & Beta, B. (2019). A Study of Something\n"
            "Interesting And Long. Journal of Examples, 4(2), 10-20.\n"
            "[2] Gamma, C. (2020). Another Paper With A Title That\n"
            "Also Wraps Across Two Lines. Conference Proceedings.\n"
            "[3] Delta, D., Epsilon, E., & Zeta, F. (2021). A Third\n"
            "Reference Entry For Good Measure. Some Venue.\n"
        )
        refs = _extract_references(text)
        assert len(refs) == 3
        assert [r.index for r in refs] == [1, 2, 3]
        assert "Alpha, A." in refs[0].raw_text and "Interesting And Long" in refs[0].raw_text
        assert "Gamma, C." in refs[1].raw_text
        assert "Delta, D." in refs[2].raw_text
        # No cross-entry bleed.
        assert "Gamma" not in refs[0].raw_text
        assert "Alpha" not in refs[1].raw_text

    def test_plain_numbered_wrapped_references_no_blank_lines(self):
        text = (
            "References\n"
            "1. Alpha, A. (2019). A Study Of Something Long Enough\n"
            "To Wrap Onto A Second Line. Journal, 1(1), 1-9.\n"
            "2. Beta, B. (2020). A Second Reference That Is Also\n"
            "Reasonably Long. Another Journal, 2(2), 5-15.\n"
        )
        refs = _extract_references(text)
        assert len(refs) == 2
        assert [r.index for r in refs] == [1, 2]
        assert "Alpha, A." in refs[0].raw_text
        assert "Beta, B." in refs[1].raw_text

    def test_reference_index_follows_marker_not_position(self):
        """If a reference is missing from the visible text (e.g. [2] was
        dropped), later entries must keep their own printed number rather
        than being renumbered positionally."""
        text = (
            "References\n"
            "[1] Alpha, A. (2019). First Paper Title Here. Journal.\n"
            "[3] Gamma, C. (2021). Third Paper Title Here. Journal.\n"
        )
        refs = _extract_references(text)
        assert [r.index for r in refs] == [1, 3]

    def test_doi_still_extracted_per_split_entry(self):
        text = (
            "References\n"
            "[1] Alpha, A. (2019). A Paper With A DOI That Wraps\n"
            "Across Lines. Journal. doi:10.1234/example.001\n"
            "[2] Beta, B. (2020). A Paper Without A DOI At All\n"
            "Just Plain Text. Journal.\n"
        )
        refs = _extract_references(text)
        assert refs[0].doi == "10.1234/example.001"
        assert refs[1].doi is None

    def test_reference_list_stops_at_appendix(self):
        text = (
            "References\n"
            "[1] Alpha, A. (2019). First Paper Title Here. Journal.\n"
            "[2] Beta, B. (2020). Second Paper Title Here. Journal.\n"
            "Appendix\n"
            "A. Survey Instrument\n"
            "This text must never be treated as a reference entry.\n"
        )
        refs = _extract_references(text)
        assert len(refs) == 2
        assert not any("Survey Instrument" in r.raw_text for r in refs)

    def test_unnumbered_references_fall_back_to_blank_line_split(self):
        """No numeric marker anywhere — blank lines remain the only
        available boundary signal, matching the prior behaviour for this
        style of reference list."""
        text = (
            "References\n"
            "Alpha, A. (2019). First unnumbered reference entry.\n"
            "\n"
            "Beta, B. (2020). Second unnumbered reference entry.\n"
        )
        refs = _extract_references(text)
        assert len(refs) == 2
        assert "Alpha, A." in refs[0].raw_text
        assert "Beta, B." in refs[1].raw_text

    def test_single_bracket_reference_does_not_force_marker_mode(self):
        """A single numbered entry is below the two-hit confidence
        threshold for marker-based splitting; it still comes back as one
        reference via the blank-line fallback (unchanged behaviour)."""
        text = "References\n[1] Alpha, A. (2019). Only Reference Entry. Journal.\n"
        refs = _extract_references(text)
        assert len(refs) == 1
        assert "Alpha, A." in refs[0].raw_text
