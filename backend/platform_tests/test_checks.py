"""Literature and architecture checks: uploads, scores, alignment, feedback."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.persistence import architecture_check as check, background
from app.persistence.findings import derive_findings
from app.portal.scores import architecture_score, literature_score
from app.review import agent2_runner, orchestrator, shared_document
from app.review.run_status import AgentRunStatus as S
from app.review.stages import ReviewStage
from app.schemas.review import Agent1RunOutcome, Agent2AvPayload, Agent2SubStageOutcome, ModuleAlignmentResult
from app.services.llm_client import LLMClientError
from platform_tests.conftest import literature_payload, make_pdf, make_result


def _upload(platform, student, project, kind, expect=202, pdf=None):
    return student("POST", f"/projects/{project['id']}/checks", expect, data={"kind": kind},
                   files={"file": ("report.pdf", pdf or make_pdf(), "application/pdf")})


def _av(matched=("Gateway", "Dashboard"), missing=(), extra=(), status="consistent"):
    return Agent2AvPayload(diagrams_detected=1, diagram_analyses=[{
        "diagram_candidate": {"diagram_id": "d1", "page": 2, "caption": "Figure 1"},
        "evidence": {"components": [{"id": "C9", "raw_text": "Queue"}]},
        "verification": {
            "status": status, "status_reasoning": "r",
            "matched_components": [{"paper_name": n, "diagram_component": n, "confidence": 1, "reasoning": "r"} for n in matched],
            "potentially_missing": [{"component": n, "reasoning": "r"} for n in missing],
            "potentially_extra": [{"text": n, "reasoning": "r"} for n in extra]}}])


def _ma(levels, components=("Gateway", "Dashboard"), modules=("Ingestion", "Web page"), used=((1,), (2,))):
    raw = {"alignments": [{"objective_index": i, "support_level": level, "supporting_modules": list(mods), "reasoning": "r"}
                          for i, (level, mods) in enumerate(zip(levels, used), 1)]}
    return agent2_runner._parse_ma_response(raw, "P", list(components), list(modules))


def _architecture_result(av=None, ma=None):
    av, ma = av or _av(), ma or _ma(["strong", "none"], used=((1,), ()))
    result = make_result("R1", agent1=Agent1RunOutcome(status=S.SKIPPED_MISSING_INPUTS, reason=check.NOT_REQUESTED),
                         av=Agent2SubStageOutcome(name="AV", status=S.COMPLETED, av_result=av),
                         ma=Agent2SubStageOutcome(name="MA", status=S.COMPLETED, reason=check.COMPONENT_BASIS, ma_result=ma))
    return result.model_copy(update={"review_aggregate_status": result.agent2.status})


def test_literature_check_has_a_score_and_feedback(platform):
    student, project = platform.project("Checks")
    run = platform.wait(student, _upload(platform, student, project, "literature")["run_id"])
    assert run["kind"] == "literature" and run["findings_count"] == 1
    assert [p["label"] for p in run["score"]["parts"]][0] == "Relevance of the cited papers"
    assert sum(p["weight"] for p in run["score"]["parts"]) == 100
    [listed] = student("GET", f"/projects/{project['id']}/submissions")
    assert (listed["kind"], listed["score"]) == ("literature", run["score"]["overall"])


def test_architecture_check_works_without_any_earlier_upload(platform):
    student, project = platform.project()
    platform.review.handler = lambda stage: _architecture_result()
    run = platform.wait(student, _upload(platform, student, project, "architecture")["run_id"])
    assert platform.review.kwargs[-1] == {"architecture_only": True}
    assert (run["kind"], run["aggregate_status"], run["agent1"]) == ("architecture", "completed", None)
    assert run["agent2_ma"]["payload_schema_version"] == "phase2.agent2ma.components.v1"
    assert [p["score"] for p in run["score"]["parts"]] == [100, 50, 50] and run["score"]["overall"] == 70
    findings = student("GET", f"/review-runs/{run['id']}/findings")
    assert [(f["source"], f["severity"]) for f in findings] == [("agent2ma", "high"), ("agent2ma", "medium")]
    assert "“Dashboard”" in findings[0]["summary"] and "Web page" in findings[1]["summary"]
    assert student("GET", f"/projects/{project['id']}")["current_stage"] == "R0"


def test_a_diagram_that_could_not_be_read_can_be_checked_again(platform):
    student, project = platform.project()
    platform.review.handler = lambda stage: _architecture_result(av=_av(status="insufficient_evidence"))
    run = platform.wait(student, _upload(platform, student, project, "architecture")["run_id"])
    assert run["can_retry"] and run["score"]["overall"] is None
    platform.review.handler = lambda stage: _architecture_result()
    student("POST", f"/review-runs/{run['id']}/retry")
    run = platform.wait(student, run["id"])
    assert run["score"]["overall"] == 70 and not run["can_retry"]


def test_the_same_file_opens_its_earlier_result(platform):
    student, project = platform.project()
    pdf = make_pdf()
    first = _upload(platform, student, project, "literature", pdf=pdf)
    platform.wait(student, first["run_id"])
    assert _upload(platform, student, project, "literature", pdf=pdf) == first
    assert list((platform.storage_root / "_staging").iterdir()) == []
    assert _upload(platform, student, project, "architecture", pdf=pdf)["run_id"] != first["run_id"]


def test_checks_are_private_and_need_an_open_project(platform):
    student, project = platform.project("Closed checks")
    assert _upload(platform, platform.student(), project, "literature", 404) == "PROJECT_NOT_FOUND"
    assert _upload(platform, platform.faculty("Closed checks"), project, "literature", 403) == "FORBIDDEN"
    platform.sql("UPDATE projects SET status = 'archived' WHERE id = :id", id=project["id"])
    assert _upload(platform, student, project, "literature", 409) == "PROJECT_CLOSED"


def test_project_feedback_lists_everything_faculty_wrote(platform):
    student, project = platform.project("Feedback")
    faculty, path = platform.faculty("Feedback"), f"/projects/{project['id']}/feedback"
    run = platform.wait(student, _upload(platform, student, project, "literature")["run_id"])
    [finding] = faculty("GET", f"/review-runs/{run['id']}/findings")
    faculty("POST", f"/review-runs/{run['id']}/feedback", 201, json={"body": "Good start."})
    faculty("POST", f"/findings/{finding['id']}/feedback", 201, json={"body": "Cite this."})
    listed = student("GET", path)
    assert [(f["body"], f["finding_summary"], f["kind"]) for f in listed] == [
        ("Cite this.", finding["summary"], "literature"), ("Good start.", None, "literature")]
    assert platform.student()("GET", path, 404) == "PROJECT_NOT_FOUND"


# ── Scores ───────────────────────────────────────────────────────────────────


def test_no_score_is_shown_for_what_the_ai_could_not_assess():
    payload = json.loads(literature_payload().model_dump_json())
    assert literature_score(payload).overall is not None
    payload["objective_alignment"]["alignments"][0]["reasoning"] = (
        "Objective alignment analysis could not be completed due to an LLM error.")
    score = literature_score(payload)
    assert score.overall is None and "Run the review again" in score.note
    assert [p.score is None for p in score.parts] == [False, False, False, True, False]


@pytest.mark.parametrize("av, ma, parts, overall", [
    (_av(), _ma(["strong", "strong"]), [100, 100, 100], 100),
    (_av(missing=["Logger"], extra=["Cache"]), _ma(["strong", "moderate"]), [50, 84, 100], 74),
    (_av(status="insufficient_evidence"), _ma(["strong", "strong"]), [None, 100, 100], None),
    (_av(), None, [100, None, None], None),
])
def test_architecture_score(av, ma, parts, overall):
    score = architecture_score(av.model_dump(mode="json"), ma and ma.model_dump(mode="json"), check.COMPONENT_BASIS)
    assert ([p.score for p in score.parts], score.overall) == (parts, overall)


def test_an_undetected_component_counts_once():
    av = _av(missing=["Logger"]).model_dump(mode="json")
    av["diagram_analyses"][0]["verification"]["matched_components"].append(
        {"paper_name": "Logger", "diagram_component": None, "confidence": 0, "reasoning": "Not detected."})
    assert architecture_score(av, None, None).parts[0].score == 67  # two of three


# ── The check itself ─────────────────────────────────────────────────────────


class _Client:
    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def chat_json(self, system_prompt, user_prompt):
        self.prompts.append(user_prompt)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _shared(modules="M1. Ingestion: Reads data.\nM2. Web page"):
    context = SimpleNamespace(title=SimpleNamespace(value="Demo"))
    return SimpleNamespace(registry=SimpleNamespace(text=lambda kind: modules, project_context=context),
                           extracted=None, pdf_bytes=b"")


def _run(monkeypatch, av, client, shared=None):
    outcome = Agent2SubStageOutcome(name="AV", status=S.COMPLETED if av else S.FAILED, av_result=av, reason=None if av else "x")
    monkeypatch.setattr(agent2_runner, "_av_sync_pipeline", lambda *_: outcome)
    return asyncio.run(check._check(shared or _shared(), None, client))


def test_components_of_the_diagram_are_compared_with_the_modules(monkeypatch):
    client = _Client({"alignments": [
        {"component_index": 1, "support_level": "strong", "supporting_modules": [1], "reasoning": "Reads data."},
        {"component_index": 2, "support_level": "none", "supporting_modules": [], "reasoning": "Nothing shows it."}]})
    result = _run(monkeypatch, _av(missing=["Logger"], extra=["C9"]), client)
    # "Logger" is not in the diagram; the bare id C9 is replaced by its label.
    assert result.ma.ma_result.objectives == ["Gateway", "Dashboard", "Queue"]
    assert "1. Gateway\n2. Dashboard\n3. Queue" in client.prompts[0] and "1. Ingestion: Reads data." in client.prompts[0]
    assert result.ma.reason == check.COMPONENT_BASIS and result.ma.status == S.PARTIAL
    assert result.ma.warnings == ["Component 3 missing from MA response."]


@pytest.mark.parametrize("av, shared, reason", [
    (_av(), _shared(modules=""), "Missing execution inputs: modules"),
    (_av(matched=()), _shared(), check.NO_COMPONENTS),
    (None, _shared(), check.NO_COMPONENTS),
])
def test_alignment_is_skipped_with_a_reason(monkeypatch, av, shared, reason):
    client = _Client({})
    result = _run(monkeypatch, av, client, shared)
    assert (result.ma.status, result.ma.reason, client.prompts) == (S.SKIPPED_MISSING_INPUTS, reason, [])


def test_a_module_named_like_the_component_covers_it(monkeypatch):
    client = _Client({"alignments": [
        {"component_index": 1, "support_level": "moderate", "supporting_modules": [2], "reasoning": "Shown there."},
        {"component_index": 2, "support_level": "none", "supporting_modules": [], "reasoning": "No."}]})
    shared = _shared(modules="M1. Gate-way: Reads data.\nM2. dashboard")
    first, second = _run(monkeypatch, _av(), client, shared).ma.ma_result.alignments
    assert (first.supporting_modules, first.support_level.value) == ([2, 1], "moderate")
    assert (second.supporting_modules, second.support_level.value) == ([2], "strong")


def test_llm_failure_is_reported(monkeypatch):
    assert _run(monkeypatch, _av(), _Client(LLMClientError("down"))).ma.status == S.FAILED


def test_missing_modules_and_components_become_findings():
    assert derive_findings(_architecture_result(ma=_ma(["strong", "strong"]))) == []
    result = _architecture_result()
    result.agent2.ma = Agent2SubStageOutcome(name="MA", status=S.SKIPPED_MISSING_INPUTS, reason=check.NO_COMPONENTS)
    [finding] = derive_findings(result)
    assert finding.severity == "high" and "No components could be read" in finding.summary


def test_the_literature_agent_does_not_run(monkeypatch):
    for owner, names in ((agent2_runner, ("ArchitectureExtractor",)),
                         (orchestrator, ("run_agent1", "run_agent2", "build_clients_for_run", "run_review")),
                         (shared_document, ("extract_document",))):
        for name in names:
            monkeypatch.setattr(owner, name, getattr(owner, name))
    calls = []

    async def original(*_):
        calls.append("original")
        return "original"
    monkeypatch.setattr(orchestrator, "run_agent1", original)
    monkeypatch.setattr(orchestrator, "run_agent2", original)

    async def review(*_):
        await orchestrator.run_agent1(None, ReviewStage.R1, None)
        await orchestrator.run_agent2(None, ReviewStage.R1, None, None)
        return _architecture_result()
    monkeypatch.setattr(orchestrator, "run_review", review)

    async def checked(*_):
        calls.append("architecture")
    monkeypatch.setattr(check, "_check", checked)
    asyncio.run(background.run_review(architecture_only=True))
    asyncio.run(background.run_review())
    assert calls == ["architecture", "original", "original"]
