"""
Gate 2 — Citation Extractor Tests.

Covers:
  - numeric single citation
  - numeric comma-separated list
  - numeric range expansion
  - mixed list + range
  - author-year parenthetical
  - author-year with et al.
  - author-year narrative form
  - multiple citation types in same text
  - empty / no-citation text
  - malformed / unsupported citations (do not crash)
  - char_offset and context are populated
  - unique_reference_indices is correct
"""

import pytest

from app.services.citation_extractor import extract_citations


class TestNumericCitations:
    def test_single_numeric(self):
        result = extract_citations("Deep learning [1] is widely used.")
        citations = [c for c in result.citations if c.citation_type == "numeric"]
        assert any(c.raw_citation == "[1]" for c in citations)
        matching = next(c for c in citations if c.raw_citation == "[1]")
        assert matching.resolved_indices == [1]

    def test_comma_separated(self):
        result = extract_citations("Several studies [2, 3] confirm this.")
        matching = next(c for c in result.citations if "[2, 3]" in c.raw_citation)
        assert 2 in matching.resolved_indices
        assert 3 in matching.resolved_indices

    def test_range_expansion(self):
        result = extract_citations("Prior work [4-6] established this.")
        matching = next(c for c in result.citations if "4" in c.raw_citation)
        assert matching.resolved_indices == [4, 5, 6]

    def test_mixed_list_and_range(self):
        result = extract_citations("As shown in [1,2-4,6].")
        matching = next(c for c in result.citations if "2-4" in c.raw_citation)
        assert set(matching.resolved_indices) == {1, 2, 3, 4, 6}

    def test_multiple_citations_in_text(self):
        result = extract_citations("First [1] then [2] and [3].")
        numeric = [c for c in result.citations if c.citation_type == "numeric"]
        assert len(numeric) >= 3

    def test_char_offset_recorded(self):
        text = "Some text [1] more text."
        result = extract_citations(text)
        matching = next(c for c in result.citations if c.raw_citation == "[1]")
        assert matching.char_offset is not None
        assert matching.char_offset == text.index("[1]")

    def test_surrounding_context_recorded(self):
        result = extract_citations("Deep learning [1] is used.")
        matching = next(c for c in result.citations if c.raw_citation == "[1]")
        assert matching.surrounding_context is not None
        assert "Deep learning" in matching.surrounding_context


class TestAuthorYearCitations:
    def test_parenthetical_author_year(self):
        result = extract_citations("This was shown (Smith, 2024).")
        matching = next(
            (c for c in result.citations if "Smith" in c.raw_citation), None
        )
        assert matching is not None
        assert matching.citation_type == "author_year"

    def test_parenthetical_et_al(self):
        result = extract_citations("As noted (Jones et al., 2022).")
        matching = next(
            (c for c in result.citations if "Jones" in c.raw_citation), None
        )
        assert matching is not None
        assert matching.citation_type == "author_year"

    def test_narrative_form(self):
        result = extract_citations("Brown (2021) demonstrated this.")
        matching = next(
            (c for c in result.citations if "Brown" in c.raw_citation), None
        )
        assert matching is not None
        assert matching.citation_type == "author_year"

    def test_narrative_et_al(self):
        result = extract_citations("Garcia et al. (2020) proposed a framework.")
        matching = next(
            (c for c in result.citations if "Garcia" in c.raw_citation), None
        )
        assert matching is not None
        assert matching.citation_type == "author_year"

    def test_author_year_resolved_indices_empty(self):
        """Author-year citations cannot resolve to numeric indices."""
        result = extract_citations("(Smith, 2024) proposed this.")
        matching = next(
            (c for c in result.citations if "Smith" in c.raw_citation), None
        )
        assert matching is not None
        assert matching.resolved_indices == []


class TestMixedAndEdgeCases:
    def test_mixed_citation_types(self):
        text = "Study [1] and (Smith, 2024) both confirm [2,3]."
        result = extract_citations(text)
        types = {c.citation_type for c in result.citations}
        assert "numeric" in types
        assert "author_year" in types

    def test_total_found_is_correct(self):
        result = extract_citations("[1] [2] [3]")
        assert result.total_found == 3

    def test_unique_reference_indices(self):
        result = extract_citations("[1] [2] [1] [3]")
        assert result.unique_reference_indices == [1, 2, 3]

    def test_empty_text_returns_empty_result(self):
        result = extract_citations("")
        assert result.total_found == 0
        assert result.citations == []

    def test_whitespace_only_text(self):
        result = extract_citations("   \n\t  ")
        assert result.total_found == 0

    def test_no_citations_in_text(self):
        result = extract_citations("This paper discusses machine learning methods.")
        assert result.total_found == 0

    def test_malformed_bracket_does_not_crash(self):
        # Incomplete bracket — should not crash, should just not match
        result = extract_citations("See [incomplete reference here")
        assert result is not None  # no exception

    def test_unsupported_pattern_does_not_crash(self):
        result = extract_citations("Reference (see appendix, p. 42) for details.")
        assert result is not None
