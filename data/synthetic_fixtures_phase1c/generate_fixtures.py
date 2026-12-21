"""
ReviewerLens — Synthetic test-fixture generator (Phase 1C dataset preparation).

Generates four PDF fixtures in this directory. Not executed by any test;
run ONCE to (re)generate the fixtures. The PDFs it writes are the
deliverable — not this script.

Theme: fictional engineering project "SmartHealth: Real-time Patient
Monitoring System using Edge AI". Consistent across R0 and R1.

All fictional references are explicitly marked [SYNTHETIC FIXTURE] so
they cannot be confused with genuine citations.
"""
from __future__ import annotations

import io
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont


HERE = Path(__file__).resolve().parent

# ──────────────────────────────────────────────────────────────────────────────
# Shared project content
# ──────────────────────────────────────────────────────────────────────────────

PROJECT_TITLE = "SmartHealth: Real-time Patient Monitoring System using Edge AI"
TEAM_LABEL   = "Team ID: SYN-2026-01   |   Guide: Dr. Faculty (synthetic)"
SYN_BANNER   = ("[SYNTHETIC TEST FIXTURE — NOT A REAL STUDENT SUBMISSION. "
                "All names, data and references are fabricated for testing.]")

ABSTRACT = (
    "Hospitals routinely monitor at-risk patients with centralised bedside "
    "telemetry that depends on continuous network connectivity and clinician "
    "attention. This project proposes SmartHealth, an edge-AI patient "
    "monitoring system in which wearable sensor nodes stream cardiac and "
    "motion signals to a nearby edge compute unit that runs an on-device "
    "anomaly detection model. Alerts are forwarded to a cloud service and "
    "a clinician dashboard, with buffered-and-retry semantics so alerts "
    "survive intermittent network loss. The system targets sub-200 ms "
    "end-to-end alerting latency on commodity ARM hardware."
)

PROBLEM_STATEMENT = (
    "Current in-hospital monitoring systems concentrate analytics in a "
    "central server, requiring reliable network paths from every bed and "
    "incurring latency that can mask early signs of cardiac deterioration. "
    "In lower-resource wards and in outpatient follow-up, continuous "
    "monitoring is either unavailable or discarded after a short window "
    "because of bandwidth, storage and clinician-attention costs. Edge AI "
    "offers a route to pre-filter and classify physiological signals "
    "locally so that only clinically meaningful events reach the central "
    "system, but existing edge solutions rarely combine low-latency "
    "on-device inference, disconnected-operation durability, and an "
    "auditable clinician-facing surface in one pipeline."
)

OBJECTIVES = [
    "Design a low-latency wearable sensor data pipeline from wrist-worn "
    "devices to an edge compute node, targeting under 50 ms sensor-to-edge "
    "latency on a commodity ARM board.",

    "Implement an on-device anomaly detection model for cardiac irregularity "
    "patterns, delivering under 200 ms inference latency with at least 92 "
    "percent sensitivity on a held-out benchmark of simulated arrhythmia "
    "traces.",

    "Build a cloud-synchronised alert dispatch service with store-and-forward "
    "durability, so that no alert is lost under intermittent connectivity of "
    "up to 60 minutes.",

    "Provide a clinician-facing dashboard that surfaces live vitals, "
    "alert-triage queues, and an immutable audit trail of every alert "
    "raised, acknowledged, or dismissed.",

    "Evaluate end-to-end system accuracy and latency on a reproducible "
    "benchmark suite that combines simulated cardiac events, planned "
    "network outages, and synthetic noise traces.",
]

LIT_SURVEY_INTRO = (
    "The literature on wearable health monitoring spans three strands: "
    "signal acquisition from wrist and chest sensors, on-device or edge "
    "classification of cardiac anomalies, and the systems architecture "
    "that connects these components to a clinical workflow. The eight "
    "works surveyed below are representative; all references are "
    "fabricated for this synthetic fixture and are not genuine citations."
)

# Eight fictional papers — authors, title, venue, year, one-paragraph summary
LIT_PAPERS = [
    {
        "key":   "[SYN-1]",
        "cite":  "A. Rao and P. Iyer, \"Low-power ECG acquisition on wrist-worn "
                 "devices,\" Journal of Wearable Health Systems (synthetic), "
                 "vol. 4, no. 2, pp. 101-118, 2024.",
        "note":  "Characterises motion-artefact contamination in wrist PPG and "
                 "proposes a dynamic sampling strategy. Reports energy-per-sample "
                 "measurements but does not integrate with downstream classification.",
    },
    {
        "key":   "[SYN-2]",
        "cite":  "L. Chen, M. Suzuki, and T. Okafor, \"Edge convolutional networks "
                 "for arrhythmia detection,\" Proc. International Symposium on "
                 "Biomedical Edge Computing (synthetic), pp. 51-60, 2023.",
        "note":  "Trains a quantised CNN on single-lead ECG for four-class "
                 "arrhythmia detection; evaluates on open benchmark traces. Does "
                 "not consider network-loss tolerance or dashboard integration.",
    },
    {
        "key":   "[SYN-3]",
        "cite":  "J. van Houten and R. Muir, \"Buffered publish-subscribe for "
                 "unreliable hospital networks,\" ACM Transactions on Health "
                 "Information Systems (synthetic), vol. 9, pp. 1-27, 2022.",
        "note":  "Presents a store-and-forward messaging layer with monotonic "
                 "delivery guarantees and backpressure handling. Focused on "
                 "messaging; no clinical application layer.",
    },
    {
        "key":   "[SYN-4]",
        "cite":  "K. Park and S. Patel, \"Clinician cognitive load in continuous "
                 "monitoring,\" Journal of Clinical Informatics (synthetic), "
                 "vol. 15, no. 4, pp. 212-229, 2023.",
        "note":  "Usability study showing that alert fatigue grows super-linearly "
                 "with raw alert volume. Motivates aggressive on-device filtering.",
    },
    {
        "key":   "[SYN-5]",
        "cite":  "D. Petersen, \"Federated model updates for edge medical devices,\" "
                 "arXiv:2309.00000 (synthetic), 2023.",
        "note":  "Proposes secure aggregation of local gradient updates across "
                 "deployed edge devices. Deployment considerations are limited to "
                 "model training; inference pipeline is out of scope.",
    },
    {
        "key":   "[SYN-6]",
        "cite":  "N. Oyelaran and G. Costa, \"On-device feature extraction for "
                 "noisy PPG signals,\" Signal Processing in Healthcare "
                 "(synthetic), vol. 7, pp. 55-74, 2024.",
        "note":  "Compares frequency-domain and wavelet-domain features under "
                 "controlled noise injection. Pipeline ends at feature vectors; "
                 "no end-to-end evaluation.",
    },
    {
        "key":   "[SYN-7]",
        "cite":  "H. Ramaswamy, \"Audit logging for clinical event streams,\" "
                 "Health Data Engineering Quarterly (synthetic), vol. 2, pp. "
                 "88-103, 2022.",
        "note":  "Design patterns for append-only, hash-chained audit logs "
                 "appropriate for clinical compliance. No alerting or dashboard "
                 "layer in scope.",
    },
    {
        "key":   "[SYN-8]",
        "cite":  "E. Novak and R. Dupont, \"Benchmarking latency in telemedicine "
                 "pipelines,\" Proc. Workshop on Reproducible Health Systems "
                 "(synthetic), pp. 15-24, 2024.",
        "note":  "Introduces an open benchmark harness for end-to-end latency "
                 "measurement. Does not include edge-AI components or offline "
                 "operation.",
    },
]

RESEARCH_GAP = (
    "The surveyed works address pieces of the problem individually — "
    "low-power signal capture [SYN-1, SYN-6], edge classification "
    "[SYN-2, SYN-5], durable messaging [SYN-3], clinician-facing UX "
    "[SYN-4], audit logging [SYN-7] and latency benchmarking [SYN-8] — "
    "but none present an integrated pipeline that is simultaneously "
    "low-latency, tolerant of transient network loss, and auditable from "
    "sensor to clinician. In particular, no evaluation jointly reports "
    "inference latency, dashboard surfacing latency, and alert durability "
    "under simulated outages. SmartHealth targets this integration gap by "
    "composing these ingredients into one pipeline and measuring them on "
    "a single benchmark harness."
)

PROPOSED_APPROACH = (
    "SmartHealth is organised as a five-tier pipeline. A wearable sensor "
    "node (M1) samples ECG and accelerometer traces. A gateway hub (M1/M2) "
    "aggregates sensor streams and computes windowed features. An edge "
    "compute node (M3) runs a quantised convolutional anomaly-detection "
    "model over the feature stream. Detected events are forwarded to a "
    "store-and-forward alert dispatcher (M4) that persists alerts locally "
    "and syncs to the cloud whenever connectivity is available. A "
    "clinician dashboard API (M5) exposes live vitals and alert queues, "
    "and an audit logger (M6) records every alert and clinician action in "
    "a hash-chained append-only log. The R0 deliverable is the literature "
    "survey, the problem framing, and the objectives above. The R1 "
    "deliverable extends this with the system architecture, module "
    "breakdown, module-to-architecture mapping, and implementation "
    "methodology described in the following sections."
)

REFERENCES_HEADER_NOTE = (
    "References below are FABRICATED FOR TESTING. They are not genuine "
    "academic citations and must not be cited elsewhere."
)

# ──────────────────────────────────────────────────────────────────────────────
# R1-only content (extends R0)
# ──────────────────────────────────────────────────────────────────────────────

ARCH_COMPONENTS = [
    ("Wearable Sensor Node",
     "Wrist-worn device with ECG and 3-axis accelerometer; samples at "
     "128 Hz; publishes raw frames over BLE to the gateway hub."),
    ("Gateway Hub",
     "Patient-side BLE receiver; buffers up to 60 s of raw frames; forwards "
     "to the edge compute node over a local wired link."),
    ("Edge Compute Node",
     "ARM-class board running the quantised CNN inference engine and the "
     "feature extractor; emits classified events to the alert dispatcher."),
    ("Alert Dispatcher",
     "Store-and-forward queue; persists alerts to local durable storage; "
     "retries cloud sync with exponential backoff."),
    ("Cloud Sync Service",
     "Receives durable alert stream from edge; de-duplicates; publishes to "
     "the dashboard API and the audit logger."),
    ("Clinician Dashboard",
     "Web surface for live vitals, alert triage, acknowledgement and "
     "dismissal. Reads from the cloud sync service."),
    ("Audit Logger",
     "Append-only hash-chained log of every alert event and every clinician "
     "action, written by the cloud sync service."),
]

MODULES = [
    ("M1 — Sensor Ingestion",
     "Reads BLE frames from the wearable node, de-duplicates by frame id, "
     "and emits a unified sensor stream to M2.",
     "Wearable Sensor Node, Gateway Hub"),
    ("M2 — Feature Extraction",
     "Windowed RR-interval and frequency-domain features over the "
     "ECG stream; motion-artefact gating using the accelerometer.",
     "Gateway Hub, Edge Compute Node"),
    ("M3 — Anomaly Detector",
     "Quantised convolutional network classifying each feature window "
     "into {normal, bradycardia, tachycardia, PVC-run}.",
     "Edge Compute Node"),
    ("M4 — Alert Dispatch",
     "Promotes qualifying classifications into durable alert records; "
     "forwards to cloud with store-and-forward retry.",
     "Alert Dispatcher, Cloud Sync Service"),
    ("M5 — Dashboard API",
     "REST surface for the clinician dashboard: live vitals streaming, "
     "alert triage, acknowledgement and dismissal endpoints.",
     "Cloud Sync Service, Clinician Dashboard"),
    ("M6 — Audit Logger",
     "Hash-chained append-only log capturing every alert transition and "
     "every clinician action for compliance review.",
     "Audit Logger"),
]

METHODOLOGY = (
    "Implementation is organised in three iterations. Iteration one "
    "delivers a single-wearable walking skeleton: M1, M2, M3 and a "
    "no-persistence M4, tested against a replay harness of recorded "
    "arrhythmia traces. Iteration two adds M4's durable queue and "
    "cloud sync, exercised by a network-outage injector that drops the "
    "edge-to-cloud link for configurable intervals. Iteration three adds "
    "M5 and M6 and the end-to-end benchmark harness that reports the "
    "three joint metrics motivated by the research gap: inference latency, "
    "dashboard surfacing latency, and alert durability under outage. Each "
    "iteration terminates with a pass on the regression suite for its "
    "scope; the final evaluation is reproduced from a single Makefile "
    "target so that results can be re-generated from the raw benchmark "
    "data."
)


# ──────────────────────────────────────────────────────────────────────────────
# PDF helpers
# ──────────────────────────────────────────────────────────────────────────────

PAGE_W, PAGE_H = fitz.paper_size("a4")      # 595 × 842 points
MARGIN_X, MARGIN_Y = 54, 54                 # ~0.75 inch
LINE_HEIGHT = 13
BODY_FONT, BODY_SIZE = "helv", 10
HEAD_FONT, HEAD_SIZE = "helv", 13
TITLE_SIZE = 18


def new_doc() -> fitz.Document:
    return fitz.open()


def add_text_page(doc: fitz.Document) -> fitz.Page:
    return doc.new_page(width=PAGE_W, height=PAGE_H)


def write_wrapped(page: fitz.Page, y: float, text: str,
                  fontsize: int = BODY_SIZE, fontname: str = BODY_FONT,
                  color=(0, 0, 0)) -> float:
    """Insert wrapped text starting at ``y``. Returns new y cursor."""
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, PAGE_H - MARGIN_Y)
    rc = page.insert_textbox(
        rect, text, fontsize=fontsize, fontname=fontname,
        color=color, align=fitz.TEXT_ALIGN_LEFT,
    )
    # insert_textbox returns a negative number on overflow; approximate the
    # consumed height by counting wrapped lines through a quick helper.
    lines = max(1, sum(
        1 + max(0, (len(para) // 90)) for para in text.split("\n")
    ))
    return y + lines * (fontsize + 2) + 6 if rc >= 0 else y + 500


def write_heading(page: fitz.Page, y: float, text: str) -> float:
    page.insert_text(
        (MARGIN_X, y + HEAD_SIZE), text,
        fontsize=HEAD_SIZE, fontname="helv", color=(0, 0, 0.5),
    )
    return y + HEAD_SIZE + 10


def write_title_block(page: fitz.Page, title: str, synthetic: bool = True) -> float:
    y = MARGIN_Y
    page.insert_text(
        (MARGIN_X, y + TITLE_SIZE), title,
        fontsize=TITLE_SIZE, fontname="helv", color=(0, 0, 0),
    )
    y += TITLE_SIZE + 12
    page.insert_text(
        (MARGIN_X, y + 10), TEAM_LABEL,
        fontsize=10, fontname="helv", color=(0.3, 0.3, 0.3),
    )
    y += 20
    if synthetic:
        page.insert_textbox(
            fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 24),
            SYN_BANNER, fontsize=9, fontname="helv",
            color=(0.6, 0, 0), align=fitz.TEXT_ALIGN_LEFT,
        )
        y += 28
    return y


def ensure_space(page: fitz.Page, doc: fitz.Document, y: float, need: float):
    """If there isn't `need` points left, start a new page and return (page, y_new)."""
    if y + need > PAGE_H - MARGIN_Y:
        page = add_text_page(doc)
        return page, MARGIN_Y
    return page, y


# ──────────────────────────────────────────────────────────────────────────────
# Section writers (shared between R0 and R1)
# ──────────────────────────────────────────────────────────────────────────────

def write_abstract(page, doc, y):
    y = write_heading(page, y, "Abstract")
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 200)
    page.insert_textbox(rect, ABSTRACT, fontsize=BODY_SIZE, fontname=BODY_FONT,
                        align=fitz.TEXT_ALIGN_LEFT)
    return page, y + 140


def write_problem_statement(page, doc, y):
    y = write_heading(page, y, "1. Problem Statement")
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 200)
    page.insert_textbox(rect, PROBLEM_STATEMENT, fontsize=BODY_SIZE,
                        fontname=BODY_FONT, align=fitz.TEXT_ALIGN_LEFT)
    return page, y + 140


def write_objectives(page, doc, y):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "2. Objectives")
    for i, obj in enumerate(OBJECTIVES, start=1):
        page, y = ensure_space(page, doc, y, 60)
        rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 80)
        page.insert_textbox(rect, f"{i}. {obj}", fontsize=BODY_SIZE,
                            fontname=BODY_FONT, align=fitz.TEXT_ALIGN_LEFT)
        y += 60
    return page, y + 4


def write_literature_survey(page, doc, y, include_all=True):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "3. Literature Survey")
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 80)
    page.insert_textbox(rect, LIT_SURVEY_INTRO, fontsize=BODY_SIZE,
                        fontname=BODY_FONT, align=fitz.TEXT_ALIGN_LEFT)
    y += 60
    papers = LIT_PAPERS if include_all else LIT_PAPERS[:3]
    for p in papers:
        page, y = ensure_space(page, doc, y, 70)
        page.insert_text((MARGIN_X, y + BODY_SIZE), p["key"],
                         fontsize=BODY_SIZE, fontname="helv",
                         color=(0.2, 0.2, 0.6))
        rect = fitz.Rect(MARGIN_X + 40, y, PAGE_W - MARGIN_X, y + 70)
        page.insert_textbox(rect, f"{p['cite']}\n    {p['note']}",
                            fontsize=BODY_SIZE, fontname=BODY_FONT,
                            align=fitz.TEXT_ALIGN_LEFT)
        y += 66
    return page, y + 4


def write_research_gap(page, doc, y):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "4. Research Gap")
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 200)
    page.insert_textbox(rect, RESEARCH_GAP, fontsize=BODY_SIZE,
                        fontname=BODY_FONT, align=fitz.TEXT_ALIGN_LEFT)
    return page, y + 150


def write_proposed_approach(page, doc, y):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "5. Proposed Approach")
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 240)
    page.insert_textbox(rect, PROPOSED_APPROACH, fontsize=BODY_SIZE,
                        fontname=BODY_FONT, align=fitz.TEXT_ALIGN_LEFT)
    return page, y + 180


def write_references(page, doc, y):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "References")
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 40)
    page.insert_textbox(rect, REFERENCES_HEADER_NOTE, fontsize=9,
                        fontname=BODY_FONT, color=(0.5, 0, 0),
                        align=fitz.TEXT_ALIGN_LEFT)
    y += 30
    for i, p in enumerate(LIT_PAPERS, start=1):
        page, y = ensure_space(page, doc, y, 36)
        rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 36)
        page.insert_textbox(rect, f"[{i}] {p['cite']} [SYNTHETIC FIXTURE]",
                            fontsize=BODY_SIZE, fontname=BODY_FONT,
                            align=fitz.TEXT_ALIGN_LEFT)
        y += 30
    return page, y + 4


# ─── R1-only writers ─────────────────────────────────────────────────────────

def draw_architecture_diagram(page, y):
    """Draw a simple block-and-arrow architecture diagram with box labels
    that match the Architecture Component Descriptions below."""
    y = write_heading(page, y, "6. System Architecture")
    page.insert_text(
        (MARGIN_X, y + 14),
        "Block-and-arrow view. Component names here match section 7.",
        fontsize=9, fontname=BODY_FONT, color=(0.4, 0.4, 0.4),
    )
    y += 20

    # Layout: 7 boxes arranged in 3 rows.
    boxes = [
        ("Wearable\nSensor Node",   60,  10),
        ("Gateway Hub",             220, 10),
        ("Edge Compute\nNode",      380, 10),
        ("Alert Dispatcher",        140, 140),
        ("Cloud Sync\nService",     300, 140),
        ("Audit Logger",            460, 140),
        ("Clinician\nDashboard",    300, 260),
    ]
    boxw, boxh = 130, 60

    for label, dx, dy in boxes:
        rect = fitz.Rect(MARGIN_X + dx, y + dy,
                         MARGIN_X + dx + boxw, y + dy + boxh)
        page.draw_rect(rect, color=(0, 0, 0.5), fill=(0.93, 0.95, 1.0),
                       width=1.2)
        page.insert_textbox(rect, label, fontsize=9, fontname="helv",
                            color=(0, 0, 0.3),
                            align=fitz.TEXT_ALIGN_CENTER)

    def arrow(a_idx, b_idx):
        ax = MARGIN_X + boxes[a_idx][1] + boxw / 2
        ay = y + boxes[a_idx][2] + boxh / 2
        bx = MARGIN_X + boxes[b_idx][1] + boxw / 2
        by = y + boxes[b_idx][2] + boxh / 2
        page.draw_line((ax, ay), (bx, by), color=(0.2, 0.2, 0.2), width=0.8)

    arrow(0, 1)   # Sensor → Gateway
    arrow(1, 2)   # Gateway → Edge
    arrow(2, 3)   # Edge → Alert Dispatcher
    arrow(3, 4)   # Alert Dispatcher → Cloud Sync
    arrow(4, 5)   # Cloud Sync → Audit Logger
    arrow(4, 6)   # Cloud Sync → Dashboard
    return y + 340


def write_architecture_components(page, doc, y):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "7. Architecture Component Descriptions")
    for name, desc in ARCH_COMPONENTS:
        page, y = ensure_space(page, doc, y, 60)
        page.insert_text((MARGIN_X, y + BODY_SIZE), name,
                         fontsize=BODY_SIZE, fontname="helv",
                         color=(0, 0, 0.5))
        rect = fitz.Rect(MARGIN_X + 10, y + 14, PAGE_W - MARGIN_X, y + 70)
        page.insert_textbox(rect, desc, fontsize=BODY_SIZE,
                            fontname=BODY_FONT, align=fitz.TEXT_ALIGN_LEFT)
        y += 60
    return page, y + 4


def write_modules(page, doc, y):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "8. Modules")
    for name, desc, maps_to in MODULES:
        page, y = ensure_space(page, doc, y, 80)
        page.insert_text((MARGIN_X, y + BODY_SIZE), name,
                         fontsize=BODY_SIZE, fontname="helv",
                         color=(0, 0, 0.5))
        rect = fitz.Rect(MARGIN_X + 10, y + 14, PAGE_W - MARGIN_X, y + 80)
        page.insert_textbox(
            rect, f"{desc}\nMaps to: {maps_to}",
            fontsize=BODY_SIZE, fontname=BODY_FONT,
            align=fitz.TEXT_ALIGN_LEFT,
        )
        y += 76
    return page, y + 4


def write_module_mapping_table(page, doc, y):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "9. Module-to-Architecture Mapping")
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 24)
    page.insert_textbox(
        rect,
        "Mapping each module in section 8 to one or more architecture "
        "components in section 7.",
        fontsize=9, fontname=BODY_FONT, color=(0.4, 0.4, 0.4),
        align=fitz.TEXT_ALIGN_LEFT,
    )
    y += 20
    header = f"{'Module':<22}  {'Maps to architecture component(s)'}"
    page.insert_text((MARGIN_X, y + BODY_SIZE), header,
                     fontsize=BODY_SIZE, fontname="helv",
                     color=(0.1, 0.1, 0.1))
    y += 18
    for name, _desc, maps_to in MODULES:
        short = name.split(" — ")[0]
        label = name.split(" — ")[1]
        row = f"{short:<4} {label:<16}   →   {maps_to}"
        page, y = ensure_space(page, doc, y, 20)
        page.insert_text((MARGIN_X, y + BODY_SIZE), row,
                         fontsize=BODY_SIZE, fontname=BODY_FONT,
                         color=(0, 0, 0))
        y += 16
    return page, y + 6


def write_methodology(page, doc, y):
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "10. Implementation Methodology")
    rect = fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + 260)
    page.insert_textbox(rect, METHODOLOGY, fontsize=BODY_SIZE,
                        fontname=BODY_FONT, align=fitz.TEXT_ALIGN_LEFT)
    return page, y + 200


# ──────────────────────────────────────────────────────────────────────────────
# Fixture builders
# ──────────────────────────────────────────────────────────────────────────────

def build_r0() -> Path:
    doc = new_doc()
    page = add_text_page(doc)
    y = write_title_block(page, PROJECT_TITLE)
    page, y = write_abstract(page, doc, y)
    page, y = write_problem_statement(page, doc, y)
    page, y = write_objectives(page, doc, y)
    page, y = write_literature_survey(page, doc, y, include_all=True)
    page, y = write_research_gap(page, doc, y)
    page, y = write_proposed_approach(page, doc, y)
    # References on their own page so the heading is always visible to
    # the deterministic identifier.
    ref_page = add_text_page(doc)
    _, _ = write_references(ref_page, doc, MARGIN_Y)
    out = HERE / "synthetic_r0_complete.pdf"
    doc.save(out)
    doc.close()
    return out


def build_r1() -> Path:
    doc = new_doc()
    page = add_text_page(doc)
    y = write_title_block(page, PROJECT_TITLE + "  —  R1 Extension")
    page, y = write_abstract(page, doc, y)
    page, y = write_problem_statement(page, doc, y)
    page, y = write_objectives(page, doc, y)
    page, y = write_literature_survey(page, doc, y, include_all=True)
    page, y = write_research_gap(page, doc, y)
    page, y = write_proposed_approach(page, doc, y)

    # R1-only block starts on a fresh page so the diagram has room.
    arch_page = add_text_page(doc)
    draw_architecture_diagram(arch_page, MARGIN_Y)

    comp_page = add_text_page(doc)
    _, _ = write_architecture_components(comp_page, doc, MARGIN_Y)

    mod_page = add_text_page(doc)
    _, _ = write_modules(mod_page, doc, MARGIN_Y)

    map_page = add_text_page(doc)
    _, y_map = write_module_mapping_table(map_page, doc, MARGIN_Y)
    _, _ = write_methodology(map_page, doc, y_map + 12)

    ref_page = add_text_page(doc)
    _, _ = write_references(ref_page, doc, MARGIN_Y)

    out = HERE / "synthetic_r1_complete.pdf"
    doc.save(out)
    doc.close()
    return out


def build_incomplete() -> Path:
    doc = new_doc()
    page = add_text_page(doc)
    y = write_title_block(page, PROJECT_TITLE + "  —  (Draft, incomplete)")
    page, y = write_problem_statement(page, doc, y)
    page, y = write_objectives(page, doc, y)
    page, y = write_literature_survey(page, doc, y, include_all=False)
    # Deliberately omit Research Gap and References.
    out = HERE / "synthetic_incomplete.pdf"
    doc.save(out)
    doc.close()
    return out


def build_image_only() -> Path:
    """Render page bitmaps with Pillow and wrap them in a PDF with no text
    layer. extract_document should produce empty text for every page."""
    doc = new_doc()
    # A4 at 110 dpi ~ (917 × 1298) px — plenty for OCR fixtures.
    w_px, h_px = 1024, 1448
    try:
        font = ImageFont.truetype("arial.ttf", 22)
        head = ImageFont.truetype("arialbd.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
        head = ImageFont.load_default()

    pages_text = [
        (f"{PROJECT_TITLE}",
         SYN_BANNER + "\n\nThis PDF is image-only — no text layer.\n\n"
         "It exists to verify the pipeline's response to a scanned "
         "document whose text is NOT extractable by fitz.get_text()."),
        ("Problem Statement (rendered as image)",
         PROBLEM_STATEMENT),
    ]

    for title, body in pages_text:
        img = Image.new("RGB", (w_px, h_px), "white")
        draw = ImageDraw.Draw(img)
        draw.text((80, 80),  title, fill="black", font=head)
        # Wrap body at ~95 chars/line.
        lines = []
        for para in body.split("\n"):
            while len(para) > 95:
                cut = para.rfind(" ", 0, 95)
                if cut <= 0:
                    cut = 95
                lines.append(para[:cut])
                para = para[cut:].strip()
            lines.append(para)
        y = 140
        for line in lines:
            draw.text((80, y), line, fill="black", font=font)
            y += 30

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)

        page = doc.new_page(width=PAGE_W, height=PAGE_H)
        page.insert_image(
            fitz.Rect(0, 0, PAGE_W, PAGE_H),
            stream=buf.getvalue(),
        )
    out = HERE / "synthetic_image_only.pdf"
    doc.save(out)
    doc.close()
    return out


# ──────────────────────────────────────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────────────────────────────────────

def main() -> None:
    for fn, label in (
        (build_r0,         "synthetic_r0_complete.pdf"),
        (build_r1,         "synthetic_r1_complete.pdf"),
        (build_incomplete, "synthetic_incomplete.pdf"),
        (build_image_only, "synthetic_image_only.pdf"),
    ):
        path = fn()
        # Verify the file is openable and report page count + text size.
        with fitz.open(path) as d:
            total_text = sum(len(p.get_text()) for p in d)
            print(f"{label:38s}  pages={d.page_count}  text_chars={total_text}")


if __name__ == "__main__":
    main()
