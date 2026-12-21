"""
Gate 2 — Reference Mapper Tests.

Covers:
  - successful numeric match
  - successful author-year match
  - unmatched citation (no corresponding reference)
  - uncited reference (exists but never cited)
  - ambiguous author-year (two refs with same author+year)
  - positional index assignment when index field is None
  - totals are accurate
"""

from app.schemas.literature import ReferenceEntry
from app.services.citation_extractor import extract_citations
from app.services.reference_mapper import map_references, ReferenceMapStatus


def _make_refs(*raw_texts: str) -> list[ReferenceEntry]:
    return [ReferenceEntry(index=i + 1, raw_text=t) for i, t in enumerate(raw_texts)]


class TestNumericMapping:
    def test_single_match(self):
        cites = extract_citations("Deep learning [1] is useful.")
        refs = _make_refs("LeCun, Y. (2015). Deep Learning. Nature.")
        result = map_references(cites, refs)
        matched = [m for m in result.mapped if m.status == ReferenceMapStatus.MATCHED]
        assert any(m.reference_index == 1 for m in matched)

    def test_multi_index_citation_matches_first(self):
        cites = extract_citations("As shown [1, 2].")
        refs = _make_refs(
            "Author A (2020). Paper A.",
            "Author B (2021). Paper B.",
        )
        result = map_references(cites, refs)
        # [1,2] produces one MappedReference that should be MATCHED
        matched = [m for m in result.mapped if m.status == ReferenceMapStatus.MATCHED]
        assert len(matched) >= 1

    def test_unmatched_citation(self):
        cites = extract_citations("See [99] for details.")
        refs = _make_refs("Author A (2020). Paper A.")
        result = map_references(cites, refs)
        unmatched = [m for m in result.mapped if m.status == ReferenceMapStatus.UNMATCHED]
        assert len(unmatched) >= 1

    def test_uncited_reference(self):
        cites = extract_citations("Study [1] is relevant.")
        refs = _make_refs(
            "Author A (2020). Paper A.",
            "Author B (2021). Paper B. — never cited",
        )
        result = map_references(cites, refs)
        assert result.total_uncited >= 1
        uncited_texts = [r.raw_text for r in result.uncited_references]
        assert any("never cited" in t for t in uncited_texts)

    def test_range_citation_matches_all(self):
        cites = extract_citations("[1-3] discuss this.")
        refs = _make_refs("A (2020).", "B (2021).", "C (2022).")
        result = map_references(cites, refs)
        # All three should resolve; mapped entry should be MATCHED
        matched = [m for m in result.mapped if m.status == ReferenceMapStatus.MATCHED]
        assert len(matched) >= 1


class TestAuthorYearMapping:
    def test_author_year_match(self):
        cites = extract_citations("Smith (2024) proposed a new approach.")
        refs = _make_refs("Smith, J. (2024). A New Approach. ICML.")
        result = map_references(cites, refs)
        matched = [m for m in result.mapped if m.status == ReferenceMapStatus.MATCHED]
        assert len(matched) >= 1
        assert matched[0].reference_index == 1

    def test_author_year_unmatched(self):
        cites = extract_citations("Jones (2019) described the method.")
        refs = _make_refs("Smith, J. (2024). A New Approach.")
        result = map_references(cites, refs)
        unmatched = [m for m in result.mapped if m.status == ReferenceMapStatus.UNMATCHED]
        assert len(unmatched) >= 1

    def test_ambiguous_author_year(self):
        """Two references with same first author and year → AMBIGUOUS."""
        cites = extract_citations("(Smith, 2020) showed improvements.")
        refs = _make_refs(
            "Smith, A. (2020). Paper One. Nature.",
            "Smith, B. (2020). Paper Two. Science.",
        )
        result = map_references(cites, refs)
        ambiguous = [m for m in result.mapped if m.status == ReferenceMapStatus.AMBIGUOUS]
        assert len(ambiguous) >= 1
        assert ambiguous[0].ambiguity_note is not None


class TestMappingTotals:
    def test_totals_are_accurate(self):
        cites = extract_citations("[1] used. [2] used. [99] unknown.")
        refs = _make_refs(
            "A (2020).",
            "B (2021).",
            "C (2022). — uncited",
        )
        result = map_references(cites, refs)
        assert result.total_references == 3
        assert result.total_cited == 2
        assert result.total_uncited == 1
        assert result.total_unmatched_citations >= 1

    def test_positional_index_assigned_when_none(self):
        """References without an explicit index get positional indices."""
        cites = extract_citations("[1] [2]")
        # No index set — mapper should assign 1,2 by position
        refs = [
            ReferenceEntry(raw_text="Author A (2020). Paper A."),
            ReferenceEntry(raw_text="Author B (2021). Paper B."),
        ]
        result = map_references(cites, refs)
        matched = [m for m in result.mapped if m.status == ReferenceMapStatus.MATCHED]
        assert len(matched) == 2
