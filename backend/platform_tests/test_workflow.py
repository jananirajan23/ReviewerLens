"""The full review workflow over HTTP: submit, review, feedback, actions, stages."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from app.review.run_status import AgentRunStatus as S
from app.schemas.review import Agent1RunOutcome, Agent2AvPayload, Agent2SubStageOutcome
from platform_tests.conftest import literature_payload, make_pdf, make_result


def _stage(project, name):
    return next(s for s in project["stages"] if s["stage"] == name)


def test_r0_to_approval(platform):
    student, project = platform.project("Workflow")
    faculty = platform.faculty("workflow")  # scope matching ignores case
    pid = project["id"]
    assert project["status"] == "draft" and project["current_stage"] == "R0"
    assert [s["unlocked"] for s in project["stages"]] == [True, False, False, False]
    assert platform.submit(student, pid, "R1", 409) == "STAGE_NOT_UNLOCKED"
    assert faculty("POST", f"/projects/{pid}/advance", 409) == "STAGE_NOT_UNLOCKED"

    # R0 runs Agent 1 only.
    run = platform.wait(student, platform.submit(student, pid, "R0", objectives="Detect faults")["run_id"])
    assert run["aggregate_status"] == "completed"
    assert run["agent1"]["payload"]["project_title"] == "Fault detection"
    assert "scores" not in run["agent1"]["payload"]
    assert run["agent2_av"]["status"] == run["agent2_ma"]["status"] == "not_applicable"
    assert run["agent2_av"]["applicable"] is False
    pdf, _, stage, overrides = platform.review.calls[0]
    assert pdf.startswith(b"%PDF-") and stage == "R0" and overrides.objectives == "Detect faults"

    # Faculty turn a finding into a corrective action, which blocks R1.
    [finding] = faculty("GET", f"/review-runs/{run['id']}/findings")
    assert finding["source"] == "agent1" and finding["severity"] == "high"
    faculty("POST", f"/review-runs/{run['id']}/feedback", 201, json={"body": "Good start."})
    action = faculty("POST", f"/findings/{finding['id']}/corrective-actions", 201, json={
        "instruction": "Cite work on early detection.", "assigned_to": student.user["id"]})
    assert action["instruction"] == "Cite work on early detection."
    assert set(action["allowed_transitions"]) == {"resolved", "rejected"}
    project = student("GET", f"/projects/{pid}")
    assert project["status"] == "needs_revision" and project["open_actions"] == 1
    assert _stage(project, "R0")["blocking_actions"] == 1 and not _stage(project, "R1")["unlocked"]
    assert platform.submit(student, pid, "R1", 409) == "STAGE_NOT_UNLOCKED"
    assert faculty("PATCH", f"/findings/{finding['id']}", 409, json={"is_dismissed": True}) == "FINDING_HAS_ACTIONS"

    # The student resubmits R0 and works the action; only faculty can close it.
    path = f"/corrective-actions/{action['id']}"
    assert student("PATCH", path, 409, json={"status": "resolved"}) == "INVALID_TRANSITION"
    student("PATCH", path, json={"status": "in_progress"})
    fix = platform.submit(student, pid, "R0")
    platform.wait(student, fix["run_id"])
    done = student("PATCH", path, json={"status": "submitted", "resolution_submission_id": fix["submission_id"]})
    assert done["resolution_submission_id"] == fix["submission_id"]
    assert platform.submit(student, pid, "R1", 409) == "STAGE_NOT_UNLOCKED"
    closed = faculty("PATCH", path, json={"status": "resolved"})
    assert closed["closed_at"] and closed["allowed_transitions"] == []

    project = faculty("GET", f"/projects/{pid}")
    assert project["status"] == "in_review" and project["can_advance"] and project["next_stage"] == "R1"
    assert faculty("POST", f"/projects/{pid}/advance")["current_stage"] == "R1"

    # R1, R2 and FINAL run all three evaluations.
    for stage in ("R1", "R2", "FINAL"):
        run = platform.reviewed(student, pid, stage)
        assert {run[a]["status"] for a in ("agent1", "agent2_av", "agent2_ma")} == {"completed"}
        assert run["agent2_av"]["diagrams_detected"] == 1
    assert student("POST", f"/projects/{pid}/approve", 403) == "FORBIDDEN"
    approved = faculty("POST", f"/projects/{pid}/approve")
    assert approved["status"] == "approved" and not any(s["unlocked"] for s in approved["stages"])
    assert platform.submit(student, pid, "FINAL", 409) == "STAGE_NOT_UNLOCKED"

    history = student("GET", f"/projects/{pid}/submissions")
    assert [(s["stage"], s["attempt_no"]) for s in history] == [
        ("FINAL", 1), ("R2", 1), ("R1", 1), ("R0", 2), ("R0", 1)]
    events = {e["action"] for e in student("GET", f"/projects/{pid}/timeline")}
    assert {"submission_created", "review_completed", "feedback_added", "stage_advanced",
            "corrective_action_created", "corrective_action_updated", "project_approved"} <= events


def test_early_stage_blocker_holds_every_later_stage(platform):
    """Design §9.1, cumulative rule: an open R0 action also blocks R2."""
    student, project = platform.project("Cumulative")
    faculty, pid = platform.faculty("Cumulative"), project["id"]
    r0 = platform.reviewed(student, pid, "R0")
    platform.reviewed(student, pid, "R1")
    [finding] = faculty("GET", f"/review-runs/{r0['id']}/findings")
    action = faculty("POST", f"/findings/{finding['id']}/corrective-actions", 201, json={
        "instruction": "Fix the survey.", "assigned_to": student.user["id"]})
    assert "R0" in _stage(student("GET", f"/projects/{pid}"), "R2")["locked_reason"]
    assert platform.submit(student, pid, "R2", 409) == "STAGE_NOT_UNLOCKED"
    faculty("PATCH", f"/corrective-actions/{action['id']}", json={"status": "rejected"})
    platform.reviewed(student, pid, "R2")


def test_other_people_cannot_see_a_project(platform):
    student, project = platform.project("Private")
    run = platform.reviewed(student, project["id"], "R0")
    [submission] = student("GET", f"/projects/{project['id']}/submissions")
    [finding] = student("GET", f"/review-runs/{run['id']}/findings")
    for outsider in (platform.student(), platform.faculty("Elsewhere"), platform.faculty()):
        assert outsider("GET", "/projects") == []
        for path in (f"/projects/{project['id']}", f"/projects/{project['id']}/submissions",
                     f"/projects/{project['id']}/timeline", f"/projects/{project['id']}/corrective-actions",
                     f"/review-runs/{run['id']}", f"/review-runs/{run['id']}/findings",
                     f"/review-runs/{run['id']}/feedback", f"/submissions/{submission['id']}/file"):
            assert outsider("GET", path, 404).endswith("NOT_FOUND")
    outsider = platform.faculty("Elsewhere")
    outsider("POST", f"/projects/{project['id']}/advance", 404)
    outsider("POST", f"/findings/{finding['id']}/feedback", 404, json={"body": "x"})
    # Students never get reviewer powers over their own project.
    student("POST", f"/projects/{project['id']}/advance", 403)
    student("POST", f"/findings/{finding['id']}/feedback", 403, json={"body": "x"})
    student("PATCH", f"/findings/{finding['id']}", 403, json={"is_dismissed": True})
    assert platform.admin("GET", f"/projects/{project['id']}")["id"] == project["id"]


def test_upload_validation_and_download(platform):
    student, project = platform.project()
    pid, pdf = project["id"], make_pdf()
    form = {"project_id": pid, "stage": "R0"}

    def upload(name, content, expect):
        return student("POST", "/submissions", expect, data=form, files={"file": (name, content, "application/pdf")})

    assert upload("notes.txt", pdf, 400) == "INVALID_EXTENSION"
    assert upload("fake.pdf", b"not a pdf at all", 400) == "INVALID_PDF"
    assert upload("empty.pdf", b"", 400) == "EMPTY_PDF"
    assert list((platform.storage_root / "_staging").iterdir()) == []
    accepted = upload("../../evil\\my report.pdf", pdf, 202)
    platform.wait(student, accepted["run_id"])
    assert platform.submit(student, pid, "R0", 409, pdf=pdf) == "DUPLICATE_SUBMISSION"
    [submission] = student("GET", f"/projects/{pid}/submissions")
    assert submission["original_filename"] == "my report.pdf"
    assert submission["ingestion_status"] == "succeeded"
    response = platform.client.get(f"/api/submissions/{submission['id']}/file", headers=student.headers)
    assert response.content == pdf and response.headers["content-type"] == "application/pdf"


def test_oversized_upload(platform, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "max_upload_size_bytes", 100)
    student, project = platform.project()
    assert platform.submit(student, project["id"], "R0", 413) == "FILE_TOO_LARGE"


def test_concurrent_uploads_get_distinct_attempts(platform):
    student, project = platform.project()
    pid, same = project["id"], make_pdf()

    def send(pdf):
        return platform.client.post(
            "/api/submissions", headers=student.headers, data={"project_id": pid, "stage": "R0"},
            files={"file": ("report.pdf", pdf, "application/pdf")}).status_code

    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(send, [make_pdf(), make_pdf(), make_pdf(), same, same, same]))
    assert sorted(codes) == [202, 202, 202, 202, 409, 409]
    attempts = [s["attempt_no"] for s in student("GET", f"/projects/{pid}/submissions")]
    assert sorted(attempts) == [1, 2, 3, 4]


def test_partial_and_skipped_agents_are_reported_honestly(platform):
    student, project = platform.project()
    platform.reviewed(student, project["id"], "R0")
    platform.review.handler = lambda stage: make_result(
        stage,
        # NUL characters occur in extracted PDF text; PostgreSQL rejects them.
        agent1=Agent1RunOutcome(status=S.PARTIAL, result=literature_payload("weak", "A\x00B"),
                                warnings=["Contextual input missing: title"]),
        av=Agent2SubStageOutcome(name="AV", status=S.SKIPPED_MISSING_INPUTS,
                                 reason="Missing execution inputs: architecture",
                                 av_result=Agent2AvPayload(diagrams_detected=0)),
        ma=Agent2SubStageOutcome(name="MA", status=S.FAILED, reason="LLM error during MA: down"))
    run = platform.reviewed(student, project["id"], "R1")
    # Phase 1 rule: with nothing completed, the worst status wins.
    assert run["aggregate_status"] == "failed" and run["agent1"]["warnings"]
    assert run["agent1"]["payload"]["objective_alignment"]["alignments"][0]["objective_text"] == "AB"
    assert run["agent2_av"]["payload"] is None and "architecture" in run["agent2_av"]["reason"]
    assert run["agent2_ma"]["status"] == "failed" and run["agent2_ma"]["payload_schema_version"] == "none"
    sources = {f["source"] for f in student("GET", f"/review-runs/{run['id']}/findings")}
    assert sources == {"agent1", "agent2av", "agent2ma"}


def test_failed_aggregate_does_not_unlock_the_next_stage(platform):
    student, project = platform.project()
    platform.review.handler = lambda stage: make_result(
        stage, agent1=Agent1RunOutcome(status=S.FAILED, reason="no model"))
    run = platform.reviewed(student, project["id"], "R0")
    assert (run["lifecycle_status"], run["aggregate_status"]) == ("completed", "failed")
    assert platform.submit(student, project["id"], "R1", 409) == "STAGE_NOT_UNLOCKED"


def test_team_and_project_rules(platform):
    student, project = platform.project()
    team_id, mate = project["team_id"], platform.student()
    assert student("POST", "/projects", 409, json={"title": "Another"}) == "PROJECT_EXISTS"
    assert student("POST", "/teams", 409, json={"name": "Second team"}) == "ALREADY_IN_TEAM"
    assert student("POST", f"/teams/{team_id}/members", 404, json={"email": "ghost@example.com"}) == "STUDENT_NOT_FOUND"
    team = student("POST", f"/teams/{team_id}/members", json={"email": mate.user["email"]})
    assert len(team["members"]) == 2
    assert mate("GET", "/my/workspace")["project"]["id"] == project["id"]
    loner = platform.student()
    assert mate("POST", f"/teams/{team_id}/members", 403, json={"email": loner.user["email"]}) == "FORBIDDEN"
    assert student("DELETE", f"/teams/{team_id}/members/{student.user['id']}", 409) == "CREATOR_CANNOT_LEAVE"
    mate("DELETE", f"/teams/{team_id}/members/{mate.user['id']}", 204)
    assert mate("GET", "/my/workspace") == {"team": None, "project": None}
    assert student("PATCH", f"/projects/{project['id']}", json={"title": "Renamed"})["title"] == "Renamed"
    platform.reviewed(student, project["id"], "R0")
    assert student("PATCH", f"/projects/{project['id']}", 409, json={"department": "Mine"}) == "PROJECT_LOCKED"


def test_corrective_action_guards(platform):
    student, project = platform.project("Guards")
    faculty = platform.faculty("Guards")
    run = platform.reviewed(student, project["id"], "R0")
    [finding] = faculty("GET", f"/review-runs/{run['id']}/findings")
    path = f"/findings/{finding['id']}/corrective-actions"
    body = {"instruction": "Do it.", "assigned_to": student.user["id"]}
    assert faculty("POST", path, 400, json=body | {"assigned_to": platform.student().user["id"]}) == "NOT_A_TEAM_MEMBER"
    first, second = (faculty("POST", path, 201, json=body) for _ in range(2))
    student("PATCH", f"/corrective-actions/{first['id']}", json={"status": "in_progress"})
    assert student("PATCH", f"/corrective-actions/{second['id']}", 409,
                   json={"status": "in_progress"}) == "ACTION_IN_PROGRESS"
    student("PATCH", f"/corrective-actions/{first['id']}", json={"status": "submitted"})
    assert faculty("PATCH", f"/corrective-actions/{first['id']}", json={"status": "open"})["status"] == "open"
    for action in (first, second):
        faculty("PATCH", f"/corrective-actions/{action['id']}", json={"status": "rejected"})
    assert faculty("PATCH", f"/findings/{finding['id']}", json={"is_dismissed": True})["is_dismissed"]
    assert faculty("POST", path, 409, json=body) == "FINDING_DISMISSED"
    assert student("GET", f"/review-runs/{run['id']}")["findings_count"] == 0


def test_phase1_endpoints_are_still_served(platform):
    client = platform.client
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/health/db").json()["status"] == "ok"
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/api/reviews/preview", "/api/agent1/analyze-pdf", "/api/documents/upload"} <= set(paths)
