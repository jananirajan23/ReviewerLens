"""Agent 2 MA LLM-response parser (Phase 1B)."""
from __future__ import annotations

from app.review.agent2_runner import _parse_ma_response, _parse_module_list
from app.schemas.literature import SupportLevel


class TestModuleListParsing:
    def test_bullets_and_numbers(self):
        text = """\
Modules
1. User Interface
2. Authentication
3) Storage layer
- Monitoring
M4. Payment"""
        modules = _parse_module_list(text)
        # The literal "Modules" heading line is not a bullet so it's skipped.
        assert len(modules) == 5
        assert modules[0] == "User Interface"
        assert "Payment" in modules

    def test_empty_text(self):
        assert _parse_module_list("") == []

    def test_no_bullets_returns_empty(self):
        assert _parse_module_list("Just a paragraph of description.") == []


class TestResponseParsing:
    def test_happy_path(self):
        raw = {
            "alignments": [
                {
                    "objective_index": 1,
                    "objective_text": "Build UI",
                    "support_level": "strong",
                    "supporting_modules": [1, 2],
                    "reasoning": "UI module directly builds the interface.",
                },
                {
                    "objective_index": 2,
                    "objective_text": "Secure data",
                    "support_level": "moderate",
                    "supporting_modules": [3],
                    "reasoning": "Storage covers persistence but not access control.",
                },
            ],
            "unmatched_modules": [4],
        }
        result = _parse_ma_response(
            raw, "Project", ["Build UI", "Secure data"],
            ["UI", "Nav", "Storage", "Logging"],
        )
        assert len(result.alignments) == 2
        assert result.alignments[0].support_level == SupportLevel.STRONG
        assert result.strongly_supported_objectives == [1]
        assert result.unmatched_modules == [4]
        assert result.analysis_warnings == []

    def test_missing_objective_fills_placeholder(self):
        raw = {"alignments": [
            {"objective_index": 1, "support_level": "strong",
             "supporting_modules": [1], "reasoning": "ok"},
        ]}
        result = _parse_ma_response(
            raw, "Project", ["First", "Second"], ["M1"],
        )
        assert len(result.alignments) == 2
        placeholder = next(a for a in result.alignments if a.objective_index == 2)
        assert placeholder.support_level == SupportLevel.WEAK
        assert any("Objective 2 missing" in w for w in result.analysis_warnings)

    def test_malformed_entries_skipped(self):
        raw = {"alignments": [
            {"objective_index": "garbage"},
            None,
            "not a dict",
            {"objective_index": 1, "support_level": "strong",
             "supporting_modules": [], "reasoning": "x"},
        ]}
        result = _parse_ma_response(raw, "P", ["Obj"], ["M1"])
        assert len(result.alignments) == 1

    def test_out_of_range_module_index_clamped(self):
        raw = {"alignments": [
            {"objective_index": 1, "support_level": "weak",
             "supporting_modules": [1, 99, 2, "x"], "reasoning": "ok"},
        ]}
        result = _parse_ma_response(raw, "P", ["Obj"], ["M1", "M2"])
        assert result.alignments[0].supporting_modules == [1, 2]

    def test_unknown_support_level_defaults_to_weak(self):
        raw = {"alignments": [
            {"objective_index": 1, "support_level": "amazingly good",
             "supporting_modules": [1], "reasoning": "ok"},
        ]}
        result = _parse_ma_response(raw, "P", ["Obj"], ["M1"])
        assert result.alignments[0].support_level == SupportLevel.WEAK
