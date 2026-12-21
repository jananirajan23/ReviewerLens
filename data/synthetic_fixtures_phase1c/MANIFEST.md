# ReviewerLens — Synthetic Test Fixtures (Phase 1C Preparation)

**Not real student submissions.** Every PDF in this directory is a fabricated
test fixture built from a fictional engineering project. All author names,
team IDs, reference citations and venues are invented. Each reference entry
carries an explicit `[SYNTHETIC FIXTURE]` tag so it cannot be confused with a
genuine academic citation.

Theme (shared across R0 and R1):
> **SmartHealth: Real-time Patient Monitoring System using Edge AI**
> Team ID: SYN-2026-01   |   Guide: Dr. Faculty (synthetic)

The R1 fixture is a strict extension of the R0 fixture — same objectives,
same problem statement, same proposed-approach text — with the system
architecture, modules, module-to-architecture mapping, and implementation
methodology added. The architecture diagram's component labels match the
Architecture Component Descriptions text one-for-one, and every module in
the Modules section is listed in the Module-to-Architecture Mapping table.

## Files (v1 originals — preserved, unchanged)

| File | Pages | Text chars | Purpose |
|---|---:|---:|---|
| `synthetic_r0_complete.pdf` | 4 | 7,933 | Complete R0: title, abstract, problem statement, 5 numbered objectives, 8-entry literature survey, research gap, proposed approach, references. **Known issue:** only 7 of 8 references render (see `AUDIT_REPORT.md` §1). |
| `synthetic_r1_complete.pdf` | 8 | 11,508 | R1 extension of the same project. **Known issues:** only 7 of 8 references render; architecture diagram is vector-only and invisible to `DiagramDetector` (see `AUDIT_REPORT.md` §1 and §5). |
| `synthetic_incomplete.pdf` | 2 | 2,923 | Deliberately incomplete R0 draft: title, problem statement, objectives, and a short literature survey (3 entries). **No research gap. No references section.** No correction needed. |
| `synthetic_image_only.pdf` | 2 | 0 | Rendered page images with **no text layer** at all. No correction needed. |

## Files (v2 corrected copies — see `CORRECTION_REPORT.md`)

| File | Pages | Text chars | Changes vs. v1 |
|---|---:|---:|---|
| `synthetic_r0_complete_v2.pdf` | 4 | 8,142 | References re-rendered line-by-line with pre-sized rows and a false-positive-aware wrapper. All 8 references parse. |
| `synthetic_r1_complete_v2.pdf` | 8 | 11,621 | References corrected AND architecture diagram replaced with an embedded 1600×1000 PNG rendered by Pillow. `DiagramDetector` sees 1 candidate at status=architecture, confidence 0.85. |

## Section-presence matrix

(Observed by running each fixture through the Phase 1B deterministic section
identifiers.)

| Fixture | Lit. | Arch. heading | Arch. diagram detected | Modules | Methodology (reported) | References | Refs parsed |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| synthetic_r0_complete.pdf    | ✓ | — | — | — | ✓* | ✓ | 7 of 8 |
| synthetic_r0_complete_v2.pdf | ✓ | — | — | — | ✓* | ✓ | **8 of 8** |
| synthetic_r1_complete.pdf    | ✓ | ✓ | — | ✓ | ✓* | ✓ | 7 of 8 |
| synthetic_r1_complete_v2.pdf | ✓ | ✓ | **✓** | ✓ | ✓* | ✓ | **8 of 8** |
| synthetic_incomplete.pdf     | ✓ | — | — | — | — | — | 0 |
| synthetic_image_only.pdf     | — | — | — | — | — | — | 0 |

\* The methodology identifier walks headings in document order and returns
the FIRST alias match. Its alias list (`methodology.py:METHODOLOGY_ALIASES`)
includes both "proposed approach" and "implementation methodology", so R0
and R1 both report `heading_found="5. Proposed Approach"`. In R1 the
"10. Implementation Methodology" heading is also present in the PDF but is
NOT reported — the content is in `document.pages[6].text` but not in the
returned `section_text`. This is an application-side limitation, not a
fixture defect; see `CORRECTION_REPORT.md` §3.

## Objectives (identical in R0 and R1)

1. Design a low-latency wearable sensor data pipeline from wrist-worn
   devices to an edge compute node (target <50 ms sensor-to-edge latency).
2. Implement an on-device anomaly detection model for cardiac irregularity
   patterns (target <200 ms inference latency, ≥92 % sensitivity).
3. Build a cloud-synchronised alert dispatch service with store-and-forward
   durability (≤60 min offline tolerance, zero loss).
4. Provide a clinician-facing dashboard with live vitals, triage queues
   and an immutable audit trail.
5. Evaluate end-to-end accuracy and latency on a reproducible benchmark
   of simulated cardiac events, planned outages and synthetic noise.

## R1 architecture components (match the drawn diagram one-for-one)

Wearable Sensor Node, Gateway Hub, Edge Compute Node, Alert Dispatcher,
Cloud Sync Service, Audit Logger, Clinician Dashboard. Arrows:
Wearable → Gateway → Edge → Alert Dispatcher → Cloud Sync →
{Audit Logger, Clinician Dashboard}.

## R1 modules

| Module | Maps to architecture component(s) |
|---|---|
| M1 — Sensor Ingestion   | Wearable Sensor Node, Gateway Hub |
| M2 — Feature Extraction | Gateway Hub, Edge Compute Node |
| M3 — Anomaly Detector   | Edge Compute Node |
| M4 — Alert Dispatch     | Alert Dispatcher, Cloud Sync Service |
| M5 — Dashboard API      | Cloud Sync Service, Clinician Dashboard |
| M6 — Audit Logger       | Audit Logger |

## Regenerating

```powershell
C:\Users\91741\Desktop\FYP\reviewerLens\.venv312\Scripts\python.exe `
  C:\Users\91741\Desktop\FYP\reviewerLens\data\synthetic_fixtures_phase1c\generate_fixtures.py
```

Only `generate_fixtures.py` and the four PDFs live in this directory.
Nothing under `backend/`, `scripts/_protected/` or elsewhere is touched by
regenerating.
