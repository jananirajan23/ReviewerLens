"""derive_findings: pure mapping from a review result to findings (no database).

Upstream parsers and fallbacks are called for real where possible, so a change
in their wording or shape is caught here.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.persistence.findings import FindingDraft, derive_findings
from app.review import agent1_runner
from app.review.agent2_runner import _parse_ma_response
from app.review.run_status import AgentRunStatus as S
from app.review.stages import ReviewStage
from app.schemas.architecture import VerificationStatus
from app.schemas.literature import (
    ClaimedGapAssessment,
    DerivedGap,
    ObjectiveAlignmentItem,
    ObjectiveAlignmentResult,
    PaperAnalysisResult,
    PaperRecencyResult,
    Recommendation,
    ReferenceEntry,
    ResearchGapResult,
    TopicAnalysisResult,
    TopicCoverageItem,
)
from app.schemas.review import (
    Agent1PreviewPayload,
    Agent1RunOutcome,
    Agent2AvPayload,
    Agent2RunOutcome,
    Agent2SubStageOutcome,
    CombinedReviewResult,
    ModuleAlignmentItem,
    ModuleAlignmentResult,
)
from app.services.architecture_verification import ArchitectureVerifier
from app.services.citation_extractor import extract_citations
from app.services.objective_alignment import _fallback_alignment_result, _parse_alignment_result
from app.services.reference_mapper import map_references
from app.services.research_gap import _fallback_gap_result
from app.services.topic_analysis import _fallback_topic_result

RANK = ["critical", "high", "medium", "low", "info"]
ALL_CONTEXT = [f"Contextual input missing: {k}"
               for k in ("objectives", "problem_statement", "proposed_approach")]


# ── Builders ─────────────────────────────────────────────────────────────────


def objective(index, level, text=None, reasoning="because", refs=()):
    return ObjectiveAlignmentItem(
        objective_index=index, objective_text=f"Objective text {index}" if text is None else text,
        support_level=level, reasoning=reasoning, supporting_references=list(refs))


def topic(name, level, reasoning="because", refs=()):
    return TopicCoverageItem(topic=name, coverage_level=level, reasoning=reasoning,
                             supporting_references=list(refs))


def topics(*items):
    return TopicAnalysisResult(identified_topics=[i.topic for i in items], coverage=list(items))


def paper(index, category, year=None):
    return PaperAnalysisResult(
        reference_index=index, reference_raw_text=f"Ref {index}",
        recency=PaperRecencyResult(reference_index=index, year=year, category=category,
                                   reasoning="age"))


def recommend(issue, priority="medium", objectives=(), related=()):
    return Recommendation(issue_summary=issue, why_it_matters=f"why {issue}",
                          suggested_action=f"fix {issue}", priority=priority,
                          related_objective_indices=list(objectives),
                          related_topics=list(related))


def agent1(objectives=(), coverage=None, gap=None, papers=(), recs=(), survey="As in [1].",
           references=1, warnings=(), status=S.COMPLETED):
    refs = [ReferenceEntry(index=i, raw_text=f"Author{i}, Paper {i}, 2020")
            for i in range(1, references + 1)] if isinstance(references, int) else references
    extraction = extract_citations(survey)
    return Agent1RunOutcome(status=status, warnings=list(warnings), result=Agent1PreviewPayload(
        project_title="P", citation_extraction=extraction,
        reference_mapping=map_references(extraction, refs), paper_analyses=list(papers),
        topic_analysis=coverage or topics(),
        objective_alignment=(objectives if isinstance(objectives, ObjectiveAlignmentResult)
                             else ObjectiveAlignmentResult(alignments=list(objectives))),
        research_gap=gap or ResearchGapResult(), recommendations=list(recs)))


def diagram(status="consistent", number=1, page=4, caption="Figure 2: System", components=(),
            **verification):
    return {
        "diagram_candidate": {"diagram_id": f"page{page}_img{number}", "page": page,
                              "caption": caption, "confidence": 0.87},
        "evidence": {"components": list(components), "evidence_quality": {"overall": 0.41}},
        "verification": {"status": status, "status_reasoning": "status why",
                         "confidence": 0.73, **verification},
    }


def av(*diagrams, status=S.COMPLETED, detected=None):
    return Agent2SubStageOutcome(name="AV", status=status, av_result=Agent2AvPayload(
        diagrams_detected=len(diagrams) if detected is None else detected,
        diagram_analyses=list(diagrams)))


def ma(alignments, modules=("Login", "Search", "Reports"), unmatched=(), objectives=None):
    items = [ModuleAlignmentItem(objective_index=i, objective_text=f"Goal {i}", support_level=lvl,
                                 supporting_modules=list(mods), reasoning="because")
             for i, lvl, mods in alignments]
    return Agent2SubStageOutcome(name="MA", status=S.COMPLETED, ma_result=ModuleAlignmentResult(
        project_title="P", objectives=objectives or [f"Goal {i}" for i in range(1, 4)],
        modules=list(modules), alignments=items, unmatched_modules=list(unmatched)))


def review(a1=None, av_=None, ma_=None):
    a1 = a1 or Agent1RunOutcome(status=S.NOT_APPLICABLE)
    av_ = av_ or Agent2SubStageOutcome(name="AV", status=S.NOT_APPLICABLE)
    ma_ = ma_ or Agent2SubStageOutcome(name="MA", status=S.NOT_APPLICABLE)
    return CombinedReviewResult(
        stage=ReviewStage.R1, filename="r.pdf", agent1=a1,
        agent2=Agent2RunOutcome(status=S.COMPLETED, av=av_, ma=ma_),
        review_aggregate_status=S.COMPLETED)


def derive(a1=None, av_=None, ma_=None) -> list[FindingDraft]:
    """derive_findings plus the invariants every result must satisfy."""
    out = derive_findings(review(a1, av_, ma_))
    keys = [(d.source, d.fingerprint) for d in out]
    assert len(set(keys)) == len(keys)
    assert [RANK.index(d.severity) for d in out] == sorted(RANK.index(d.severity) for d in out)
    for d in out:
        assert d.source in {"agent1", "agent2av", "agent2ma"}
        assert 1 <= len(d.summary) <= 512 and 1 <= len(d.fingerprint) <= 128
        assert d.detail["category"]
        assert json.loads(json.dumps(d.detail, allow_nan=False)) == d.detail
        assert "\x00" not in d.summary and "\\u0000" not in json.dumps(d.detail)
        assert "score" not in json.dumps(d.detail) and "confidence" not in json.dumps(d.detail)
        for key in ("reasoning", "suggested_action"):
            assert isinstance(d.detail.get(key, ""), str)
    return out


def by_category(findings, category):
    return [d for d in findings if d.detail["category"] == category]


def only(findings, category):
    (match,) = by_category(findings, category)
    return match


# ── Run status ───────────────────────────────────────────────────────────────


def test_not_applicable_and_empty_results_give_nothing():
    assert derive() == []
    assert derive(Agent1RunOutcome(status=S.COMPLETED),
                  Agent2SubStageOutcome(name="AV", status=S.COMPLETED),
                  Agent2SubStageOutcome(name="MA", status=S.PARTIAL)) == []


@pytest.mark.parametrize("reason, expected, kinds", [
    ("Missing execution inputs: references, literature",
     "literature survey section and reference list", ["literature", "references"]),
    ("Literature survey text is too short.", "too little readable text", ["literature"]),
    ("No references parsed from the document.", "reference list", ["references"]),
])
def test_agent1_skipped(reason, expected, kinds):
    (d,) = derive(Agent1RunOutcome(status=S.SKIPPED_MISSING_INPUTS, reason=reason))
    assert (d.source, d.severity) == ("agent1", "high")
    assert expected in d.summary and d.detail["missing_inputs"] == kinds
    assert d.detail["suggested_action"]


@pytest.mark.parametrize("name, reason, expected", [
    ("AV", "Missing execution inputs: architecture", "system architecture section"),
    ("AV", "No architecture diagrams were confidently identified; AV cannot proceed.",
     "No architecture diagram could be identified"),
    ("MA", "Missing execution inputs: modules, objectives",
     "modules section and project objectives"),
    ("MA", "Modules section present but no module list items parsed.", "no individual modules"),
    ("MA", "No objectives available for module alignment.", "project objectives"),
    ("MA", None, "required report section"),
])
def test_agent2_skipped(name, reason, expected):
    outcome = Agent2SubStageOutcome(name=name, status=S.SKIPPED_MISSING_INPUTS, reason=reason)
    (d,) = derive(av_=outcome) if name == "AV" else derive(ma_=outcome)
    assert (d.source, d.severity) == (f"agent2{name.lower()}", "high")
    assert expected in d.summary


def test_skip_reason_set_order_does_not_matter():
    a, b = (derive(Agent1RunOutcome(status=S.SKIPPED_MISSING_INPUTS,
                                    reason=f"Missing execution inputs: {kinds}"))
            for kinds in ("literature, references", "references, literature"))
    assert a == b


def test_failed_is_info_without_exception_text():
    reason = "LLMClientError: 401 key=sk-secret"
    failed = dict(status=S.FAILED, reason=reason)
    out = derive(Agent1RunOutcome(**failed), Agent2SubStageOutcome(name="AV", **failed),
                 Agent2SubStageOutcome(name="MA", **failed))
    assert [d.source for d in out] == ["agent1", "agent2av", "agent2ma"]
    assert {d.severity for d in out} == {"info"}
    assert all("manual review" in d.summary for d in out)
    assert "sk-secret" not in repr(out) and "LLMClientError" not in repr(out)


def test_needs_manual_verification_is_info():
    (d,) = derive(Agent1RunOutcome(status=S.NEEDS_MANUAL_VERIFICATION))
    assert d.severity == "info"


# ── Agent 1 ──────────────────────────────────────────────────────────────────


def test_objective_support():
    out = derive(agent1([objective(1, "strong"), objective(2, "none", refs=[1]),
                         objective(3, "weak"), objective(4, "moderate")]))
    assert [(d.severity, d.detail["objective_index"]) for d in out] == [("high", 2), ("medium", 3)]
    assert "objective 2" in out[0].summary and "Objective text 2" in out[0].summary
    assert out[0].detail["supporting_references"] == [1]
    assert out[0].detail["reasoning"] == "because"


def test_repeated_objective_keeps_the_worst_and_shared_text_keeps_both():
    assert only(derive(agent1([objective(1, "weak"), objective(1, "none")])),
                "objective_literature_support").severity == "high"
    out = derive(agent1([objective(1, "none", "same"), objective(2, "none", "same"),
                         objective(3, "none", "")]))
    assert [d.detail["objective_index"] for d in out] == [1, 2, 3]


def test_topic_coverage():
    out = derive(agent1(coverage=topics(
        topic("OCR", "weak"), topic("Graphs", "missing", "No reasoning provided."),
        topic("Web", "strong"), topic("ocr", "missing"))))
    assert [(d.severity, d.detail["topic"]) for d in out] == [("medium", "Graphs"), ("medium", "ocr")]
    assert "reasoning" not in out[0].detail


@pytest.mark.parametrize("level, severity", [("none", "high"), ("weak", "medium"), ("strong", None)])
def test_claimed_gap(level, severity):
    out = derive(agent1(gap=ResearchGapResult(claimed_gap_assessment=ClaimedGapAssessment(
        claimed_gap_text="Nobody did X", support_level=level, reasoning="r"))))
    assert [d.severity for d in out] == ([severity] if severity else [])


def test_derived_gaps():
    gap = DerivedGap(description="No mobile studies", reasoning="r")
    out = derive(agent1(gap=ResearchGapResult(derived_gaps=[
        gap, gap, DerivedGap(description="No Tamil data", reasoning="r", related_objectives=[1])])))
    assert [(d.severity, d.detail["description"]) for d in out] == [
        ("low", "No Tamil data"), ("info", "No mobile studies")]


def test_the_same_point_is_reported_once():
    """As the LLM words it: a recommendation, a topic and a gap about one thing."""
    out = derive(agent1(
        coverage=topics(topic("Clinician alerting dashboard with audit trail", "weak")),
        gap=ResearchGapResult(derived_gaps=[
            DerivedGap(description="Missing reproducible benchmark for accuracy, latency and alert loss.", reasoning="r"),
            DerivedGap(description="No studies in rural clinics", reasoning="r")]),
        recs=[recommend("No documented clinician dashboard with audit trail", "high"),
              recommend("Missing reproducible benchmark for evaluating accuracy, latency, alert loss", "high")]))
    assert [d.detail["category"] for d in out] == ["recommendation", "topic_coverage", "derived_gap"]
    assert only(out, "topic_coverage").detail["recommendations"][0]["issue"].startswith("No documented")
    assert only(out, "derived_gap").detail["description"] == "No studies in rural clinics"


def test_partly_covered_objective_is_a_low_module_finding():
    d = only(derive(ma_=ma([(1, "moderate", [2])])),
             "objective_module_support")
    assert (d.source, d.severity) == ("agent2ma", "low") and "partly covered" in d.summary


def test_unmatched_and_partly_matched_citations_are_one_finding():
    out = derive(agent1(survey="A [1]. B [7]. B again [7]. C (Zed, 2019). D [1, 99].", references=1))
    (d,) = out
    assert (d.severity, d.detail["category"]) == ("medium", "unmatched_citations")
    assert d.detail["citations"] == ["[7]", "(Zed, 2019)", "[1, 99]"]
    assert d.summary.startswith("3 in-text citations")
    assert d.detail["examples"][0]["context"]


def test_uncited_references_ignore_grouped_citations():
    # Upstream reports 2, 3 and 4 as uncited: it credits "[1, 2-3]" to 1 only.
    (d,) = derive(agent1(survey="Studied in [1, 2-3].", references=4))
    assert (d.severity, d.detail["reference_indices"]) == ("low", [4])
    assert d.summary.startswith("1 reference is listed but not cited")
    assert derive(agent1(survey="Studied in [1-4].", references=4)) == []


def test_ambiguous_author_year_candidates_are_not_called_uncited():
    refs = [ReferenceEntry(index=i, raw_text=f"Smith, Paper {i}, 2024") for i in (1, 2)]
    assert derive(agent1(survey="See (Smith, 2024).", references=refs)) == []


def test_no_citations_detected_replaces_uncited_list():
    (d,) = derive(agent1(survey="Plain prose only.", references=6,
                         recs=[recommend("6 references are uncited", "high")]))
    assert (d.severity, d.detail["category"]) == ("medium", "no_citations_detected")
    assert d.detail["suggested_action"] == "fix 6 references are uncited"


def test_outdated_papers_are_aggregated():
    (d,) = derive(agent1(papers=[paper(1, "potentially_outdated", 1998), paper(2, "recent", 2024),
                                 paper(3, "potentially_outdated"), paper(4, "older_relevant", 2014),
                                 PaperAnalysisResult(reference_index=5, reference_raw_text="x")]))
    assert (d.severity, d.detail["reference_indices"]) == ("low", [1, 3])
    assert "[1] (1998)" in d.summary


def test_new_recommendations_follow_priority():
    out = derive(agent1(recs=[recommend("a", "low"), recommend("b", "high"), recommend("c"),
                              recommend("d", "urgent"), recommend("  "), recommend("b", "high")]))
    assert [(d.severity, d.summary) for d in out] == [
        ("high", "b"), ("medium", "c"), ("medium", "d"), ("low", "a")]
    assert out[0].detail["reasoning"] == "why b"
    assert out[0].detail["suggested_action"] == "fix b"


def test_duplicate_recommendations_are_folded_into_their_finding():
    out = derive(agent1(
        [objective(1, "none"), objective(2, "strong")], topics(topic("OCR", "missing")),
        survey="[1] and [9]", references=2,
        gap=ResearchGapResult(claimed_gap_assessment=ClaimedGapAssessment(
            claimed_gap_text="g", support_level="weak", reasoning="r")),
        recs=[recommend("Objective 1 lacks support", "low", [1]),
              recommend("Objective 1 needs papers", "high", [1]),
              recommend("OCR is absent", related=["ocr"], objectives=[2]),
              recommend("One reference is never cited"), recommend("Unmatched citation [9]"),
              recommend("The student's claimed gap is weak"),
              recommend("Objective 2 lacks comparison", objectives=[2])]))
    assert [d.summary for d in by_category(out, "recommendation")] == ["Objective 2 lacks comparison"]
    target = only(out, "objective_literature_support")
    assert target.detail["suggested_action"] == "fix Objective 1 needs papers"
    assert [r["issue"] for r in target.detail["recommendations"]] == [
        "Objective 1 needs papers", "Objective 1 lacks support"]
    for category in ("topic_coverage", "uncited_references", "unmatched_citations",
                     "claimed_research_gap"):
        assert len(only(out, category).detail["recommendations"]) == 1


def test_uncited_recommendation_is_dropped_when_upstream_count_was_wrong():
    assert derive(agent1(survey="In [1, 2].", references=2,
                         recs=[recommend("1 uncited reference")])) == []


# ── Agent 1 placeholders ─────────────────────────────────────────────────────


def test_llm_failure_fallbacks_only_give_info():
    out = derive(agent1(
        _fallback_alignment_result(["Build X", "Test Y"]), _fallback_topic_result(),
        _fallback_gap_result("Nobody did X"),
        recs=[recommend("Objectives 1 and 2 are weak", "high", [1, 2]),
              recommend("Student's claimed gap appears unsupported", "high")]))
    assert {d.severity for d in out} == {"info"}
    assert {d.detail["category"] for d in out} == {
        "objectives_not_assessed", "topics_not_assessed", "research_gap_not_assessed"}
    assert only(out, "objectives_not_assessed").detail["objective_indices"] == [1, 2]


def test_objective_missing_from_llm_response_is_info():
    parsed = _parse_alignment_result(
        {"alignments": [{"objective_index": 1, "support_level": "none", "reasoning": "r"}]},
        ["Build X", "Test Y"])
    out = derive(agent1(parsed))
    assert [(d.severity, d.detail["category"]) for d in out] == [
        ("high", "objective_literature_support"), ("info", "objectives_not_assessed")]


@pytest.mark.parametrize("echo", [agent1_runner._PLACEHOLDER_OBJECTIVE, "Objective unavailable"])
def test_placeholder_objective_is_not_held_against_the_student(echo):
    out = derive(agent1([objective(1, "none", echo)], warnings=ALL_CONTEXT[:1],
                        recs=[recommend("Objective 1 has no support", "high", [1])]))
    (d,) = out
    assert (d.severity, d.detail["category"]) == ("info", "limited_context")
    assert "project objectives" in d.summary and d.detail["missing_inputs"] == ["objectives"]


def test_placeholder_objective_text_without_the_warning():
    (d,) = derive(agent1([objective(1, "none", agent1_runner._PLACEHOLDER_OBJECTIVE)]))
    assert d.severity == "info"


def test_placeholder_text_echoed_by_the_llm_is_skipped():
    for text in (agent1_runner._PLACEHOLDER_PROBLEM, agent1_runner._PLACEHOLDER_APPROACH):
        assert derive(agent1(
            coverage=topics(topic(text, "missing")), recs=[recommend(text, "high")],
            gap=ResearchGapResult(derived_gaps=[DerivedGap(description=text, reasoning="r")]))) == []


def test_everything_is_info_when_all_core_context_was_missing():
    out = derive(agent1([objective(1, "none")], topics(topic("OCR", "missing")),
                        warnings=ALL_CONTEXT, recs=[recommend("x", "high")]))
    assert {d.severity for d in out} == {"info"} and len(out) == 3
    # One missing field alone does not soften real findings.
    out = derive(agent1(coverage=topics(topic("OCR", "missing")), warnings=ALL_CONTEXT[1:2]))
    assert [d.severity for d in out] == ["medium", "info"]


# ── Agent 2 AV ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("status, severity, category", [
    ("consistent", None, None),
    ("inconsistent", "high", "diagram_inconsistent"),
    ("insufficient_evidence", "low", "diagram_insufficient_evidence"),
    ("llm_error", "info", "verification_incomplete"),
])
def test_verification_status_as_string_or_enum(status, severity, category):
    plain, enum = (derive(av_=av(diagram(s))) for s in (status, VerificationStatus(status)))
    assert plain == enum
    assert [(d.severity, d.detail["category"]) for d in plain] == (
        [(severity, category)] if severity else [])
    for d in plain:
        assert "page 4" in d.summary and "Figure 2: System" in d.summary
        assert (d.detail["diagram_id"], d.detail["page"]) == ("page4_img1", 4)


def test_real_llm_error_result_hides_the_error():
    result = ArchitectureVerifier(llm_client=SimpleNamespace())._llm_error("HTTP 429 sk-secret")
    (d,) = derive(av_=av(diagram() | {"verification": result.model_dump()}, status=S.PARTIAL))
    assert d.severity == "info" and "manually" in d.summary and "sk-secret" not in repr(d)


def test_component_and_relationship_findings_are_aggregated_per_diagram():
    details = dict(
        potentially_missing=[{"component": "Redis", "reasoning": "caption says so"},
                             {"component": "Queue", "reasoning": ""}],
        potentially_extra=[{"component": "C1", "text": "Kafka", "reasoning": "r"},
                           {"component": "C7", "reasoning": "r"}],
        relationship_findings=[{"finding": "API bypasses auth", "evidence": "arrow C1-C2"},
                               {"finding": "No DB link", "evidence": "none"}])
    components = [{"id": "C7", "raw_text": "Nginx"}]
    out = derive(av_=av(diagram("inconsistent", components=components, **details),
                        diagram("inconsistent", number=2, components=components, **details)))
    assert [d.severity for d in out] == ["high"] * 2 + ["medium"] * 4 + ["low"] * 2
    first = [d for d in out if d.detail["diagram_id"] == "page4_img1"]
    assert [(d.severity, d.detail["category"]) for d in first] == [
        ("high", "diagram_inconsistent"), ("medium", "components_not_detected"),
        ("medium", "component_relationships"), ("low", "components_not_described")]
    absent = first[1]
    assert "not detected" in absent.summary and "missing" not in absent.summary.lower()
    assert "Redis, Queue" in absent.summary
    assert absent.detail["reasoning"] == "Redis: caption says so"
    assert "Kafka, Nginx" in first[3].summary
    assert first[2].detail["observations"][0]["evidence"] == "arrow C1-C2"


@pytest.mark.parametrize("status, missing, relationship", [
    ("consistent", "medium", "info"), ("insufficient_evidence", "low", "low")])
def test_component_severity_depends_on_verification_status(status, missing, relationship):
    out = derive(av_=av(diagram(status, potentially_missing=[{"component": "Redis"}],
                                relationship_findings=[{"finding": "A calls B"}])))
    assert only(out, "components_not_detected").severity == missing
    assert only(out, "component_relationships").severity == relationship


def test_diagrams_whose_image_could_not_be_read():
    (d,) = derive(av_=av(diagram(), detected=3))
    assert d.severity == "info" and d.summary.startswith("2 detected architecture diagrams")


@pytest.mark.parametrize("broken", [
    {}, {"verification": None}, {"verification": "oops"}, {"diagram_candidate": None},
    {"verification": {"status": None}}, {"verification": {"status": "???"}},
    {"diagram_candidate": [], "verification": {"status": {"a": 1}}, "evidence": 3},
])
def test_malformed_diagrams_become_a_manual_check(broken):
    out = derive(av_=av(broken, broken))
    assert [d.severity for d in out] == ["info", "info"]


def test_malformed_lists_are_tolerated():
    out = derive(av_=av(diagram(
        "inconsistent", page=None, caption=None, components=[None, {"id": None}, "x"],
        status_reasoning=None, uncertain_findings=[None, "scope unclear", 3],
        potentially_missing=[None, {}, "Redis", {"component": None}, {"component": "None"},
                             {"component": ["x"]}, {"name": "Queue", "reasoning": {"a": 1}}],
        potentially_extra="nope", relationship_findings=None)))
    assert [c["name"] for c in only(out, "components_not_detected").detail["components"]] == [
        "Redis", "Queue"]
    top = only(out, "diagram_inconsistent")
    assert "no. 1" in top.summary and "page" not in top.detail
    assert top.detail["uncertain_findings"] == ["scope unclear", "3"]


# ── Agent 2 MA ───────────────────────────────────────────────────────────────


def test_module_alignment():
    out = derive(ma_=ma([(1, "none", []), (2, "weak", [1]), (3, "strong", [1, 2])],
                        unmatched=[3, 2, 9]))
    assert [(d.severity, d.detail["category"]) for d in out] == [
        ("high", "objective_module_support"), ("medium", "objective_module_support"),
        ("low", "unmatched_modules")]
    assert "Goal 1" in out[0].summary and out[1].detail["supporting_modules"] == [1]
    # 2 also supports objective 3 and 9 does not exist.
    assert out[2].detail["modules"] == ["Reports"]


def test_module_alignment_not_returned_is_info():
    parsed = _parse_ma_response({"alignments": None}, "P", ["Build X", "Test Y"], ["Login"])
    (d,) = derive(ma_=Agent2SubStageOutcome(name="MA", status=S.PARTIAL, ma_result=parsed))
    assert (d.severity, d.detail["objective_indices"]) == ("info", [1, 2])


# ── Cross-cutting ────────────────────────────────────────────────────────────


def full_review():
    return (agent1([objective(1, "none"), objective(2, "weak")], topics(topic("OCR", "missing")),
                   survey="[1] [9]", references=3, papers=[paper(1, "potentially_outdated", 1990)],
                   recs=[recommend("new issue", "high")]),
            av(diagram("inconsistent", potentially_missing=[{"component": "Redis"}])),
            ma([(1, "none", []), (2, "weak", [1])], unmatched=[2]))


def test_deterministic_and_input_not_mutated():
    result = review(*full_review())
    before = result.model_dump_json()
    first = derive_findings(result)
    assert first == derive_findings(result) == derive(*full_review())
    assert result.model_dump_json() == before


def test_fingerprint_survives_rewording_and_severity_change():
    a, b = (derive(agent1([objective(1, level, text, why)]))[0] for level, text, why in (
        ("none", "Build an OCR engine.", "one"), ("weak", " build an  OCR engine", "two")))
    assert a.severity != b.severity and a.fingerprint == b.fingerprint
    c = derive(agent1([objective(1, "none", "Build a parser")]))[0]
    assert c.fingerprint != a.fingerprint


def test_lengths_and_unstorable_characters():
    long = "word " * 400
    dirty = "Tame\x00d \ud800 text"
    out = derive(
        agent1([objective(1, "none", long), objective(2, "none", dirty, dirty)],
               topics(topic(long, "missing")), recs=[recommend(long, "high")],
               gap=ResearchGapResult(derived_gaps=[DerivedGap(description=long, reasoning=long)])),
        av(diagram("inconsistent", caption=long, potentially_missing=[
            {"component": long, "reasoning": long}] * 12,
            relationship_findings=[{"finding": long, "evidence": long}])),
        ma([(1, "none", [])], objectives=[long], modules=[long] * 30, unmatched=range(1, 31)))
    assert any(len(d.summary) == 512 and d.summary.endswith("…") for d in out)
    assert any("Tamed text" in d.summary for d in out)
    json.dumps([d.detail for d in out]).encode("utf-8")
