"""
ReviewerLens — Synthetic test-fixture generator (CORRECTED copies, v2).

Produces two corrected PDFs under this directory:
    synthetic_r0_complete_v2.pdf
    synthetic_r1_complete_v2.pdf

Fixes vs v1:
    1. References list: every entry is rendered line-by-line with a
       pre-computed wrap, and every page.insert_text call is on a line
       that is known to fit. No insert_textbox overflow drops entries.
    2. R1 architecture diagram: rendered with Pillow to a 1600×1000 PNG
       and embedded via page.insert_image() so DiagramDetector sees it.

Unchanged from v1:
    - Project theme, objectives, abstract, problem statement, literature
      survey content, research gap, proposed approach, module list,
      module-to-architecture mapping, implementation methodology.
    - Synthetic banner and [SYNTHETIC FIXTURE] tags on every citation.

Does NOT overwrite v1 PDFs. The v1 files stay on disk for comparison.

Reused content constants are imported from generate_fixtures.py so the
two generators cannot drift.
"""
from __future__ import annotations

import io
import textwrap
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont

from generate_fixtures import (  # type: ignore
    PROJECT_TITLE, TEAM_LABEL, SYN_BANNER,
    ABSTRACT, PROBLEM_STATEMENT, OBJECTIVES,
    LIT_SURVEY_INTRO, LIT_PAPERS,
    RESEARCH_GAP, PROPOSED_APPROACH,
    ARCH_COMPONENTS, MODULES, METHODOLOGY,
    REFERENCES_HEADER_NOTE,
    PAGE_W, PAGE_H, MARGIN_X, MARGIN_Y,
    BODY_FONT, BODY_SIZE, HEAD_SIZE, TITLE_SIZE,
    new_doc, add_text_page,
    write_wrapped, write_heading, write_title_block,
    ensure_space,
    write_abstract, write_problem_statement, write_objectives,
    write_literature_survey, write_research_gap,
    write_proposed_approach,
    write_architecture_components, write_modules,
    write_module_mapping_table, write_methodology,
)


HERE = Path(__file__).resolve().parent


# ──────────────────────────────────────────────────────────────────────────────
# Fix 1 — references rendered line-by-line with explicit wrap
# ──────────────────────────────────────────────────────────────────────────────

import re as _re

# Body width in characters at 10 pt helv — conservative to avoid overruns.
_CHARS_PER_LINE = 100
_REF_LINE_HEIGHT = 12   # vertical advance per rendered line

# Parser head pattern mirrored from the existing extractor. Any wrapped line
# that would match this is a false-positive head candidate. Example trap:
# a continuation line starting with "2023. [SYNTHETIC FIXTURE]" matches the
# N. form and would be misread as a new reference entry.
_PARSER_HEAD_RE = _re.compile(
    r"^\s*(?:\[\s*\d+\s*\]|\d+[\.\)])\s+\S"
)


def _wrap_reference(index: int, cite: str) -> list[str]:
    """Return the physical lines the entry will occupy on the page.

    Guarantees that no CONTINUATION line (every line past the first) begins
    with a pattern the reference parser would read as a new head. If a naive
    wrap produces such a line, the word that started it is joined back onto
    the previous line with a thin non-breaking separator so textwrap cannot
    split there.
    """
    body = f"[{index}] {cite} [SYNTHETIC FIXTURE]"
    lines = textwrap.wrap(
        body,
        width=_CHARS_PER_LINE,
        break_long_words=False,
        break_on_hyphens=False,
    )
    # Pull offending continuation lines back onto the previous line, one word
    # at a time, until nothing matches the head regex (except line 0 itself,
    # which IS the head and SHOULD match).
    changed = True
    max_iter = 20
    while changed and max_iter > 0:
        changed = False
        max_iter -= 1
        for i in range(1, len(lines)):
            if _PARSER_HEAD_RE.match(lines[i]):
                # Move one word back.
                first, _, rest = lines[i].partition(" ")
                lines[i - 1] = lines[i - 1] + "\u00a0" + first  # NBSP joiner
                lines[i] = rest
                # Clean up empty lines.
                lines = [ln for ln in lines if ln]
                changed = True
                break
    return lines


def write_references_v2(page: fitz.Page, doc: fitz.Document, y: float):
    """Fully-fit references. Every line is placed with page.insert_text —
    no insert_textbox overflow path exists.

    Behaviour: any entry that would run past the page bottom moves to a
    new page before the first of its lines is placed, so no entry is
    ever split across pages AND no entry is dropped.
    """
    page, y = ensure_space(page, doc, y, 24)
    y = write_heading(page, y, "References")

    # Header note.
    for line in textwrap.wrap(REFERENCES_HEADER_NOTE, width=_CHARS_PER_LINE):
        page, y = ensure_space(page, doc, y, _REF_LINE_HEIGHT + 2)
        page.insert_text(
            (MARGIN_X, y + 10), line,
            fontsize=9, fontname=BODY_FONT, color=(0.5, 0, 0),
        )
        y += _REF_LINE_HEIGHT
    y += 8

    for i, p in enumerate(LIT_PAPERS, start=1):
        lines = _wrap_reference(i, p["cite"])
        needed = len(lines) * _REF_LINE_HEIGHT + 4
        page, y = ensure_space(page, doc, y, needed)
        for line in lines:
            page.insert_text(
                (MARGIN_X, y + 10), line,
                fontsize=BODY_SIZE, fontname=BODY_FONT, color=(0, 0, 0),
            )
            y += _REF_LINE_HEIGHT
        y += 4   # small gap between entries
    return page, y


# ──────────────────────────────────────────────────────────────────────────────
# Fix 2 — architecture diagram as an embedded raster image
# ──────────────────────────────────────────────────────────────────────────────

_ARCH_IMG_W, _ARCH_IMG_H = 1600, 1000   # 160 dpi at ~A4 landscape content area


def _render_architecture_png() -> bytes:
    """Draw the 7-component architecture as a PNG with Pillow and return
    the raw PNG bytes. Each arrow has a visible arrowhead so it is clearly
    a directed edge."""
    img = Image.new("RGB", (_ARCH_IMG_W, _ARCH_IMG_H), "white")
    d = ImageDraw.Draw(img)
    try:
        label_font = ImageFont.truetype("arialbd.ttf", 26)
        small_font = ImageFont.truetype("arial.ttf", 18)
        title_font = ImageFont.truetype("arialbd.ttf", 32)
    except OSError:
        label_font = ImageFont.load_default()
        small_font = ImageFont.load_default()
        title_font = ImageFont.load_default()

    d.text((40, 20), "SmartHealth — System Architecture",
           fill=(0, 0, 90), font=title_font)
    d.text((40, 64),
           "Seven components. Arrows are directed. "
           "[SYNTHETIC FIXTURE — not a real system.]",
           fill=(90, 90, 90), font=small_font)

    # Layout: 7 boxes with (x, y, w, h).
    box_w, box_h = 290, 130
    boxes = {
        "Wearable Sensor Node":  (60,   160, box_w, box_h),
        "Gateway Hub":           (540,  160, box_w, box_h),
        "Edge Compute Node":     (1020, 160, box_w, box_h),
        "Alert Dispatcher":      (300,  440, box_w, box_h),
        "Cloud Sync Service":    (780,  440, box_w, box_h),
        "Audit Logger":          (1260, 440, box_w - 20, box_h),
        "Clinician Dashboard":   (780,  720, box_w, box_h),
    }

    for label, (x, y, w, h) in boxes.items():
        d.rectangle([x, y, x + w, y + h], outline=(0, 0, 80),
                    fill=(230, 240, 255), width=3)
        # Centre the label within the box.
        try:
            tw, th = d.textbbox((0, 0), label, font=label_font)[2:]
        except AttributeError:
            tw, th = d.textsize(label, font=label_font)
        d.text((x + (w - tw) / 2, y + (h - th) / 2), label,
               fill=(0, 0, 90), font=label_font)

    def arrow(frm_label: str, to_label: str):
        x1, y1, w1, h1 = boxes[frm_label]
        x2, y2, w2, h2 = boxes[to_label]
        # Centre of each box.
        c1 = (x1 + w1 / 2, y1 + h1 / 2)
        c2 = (x2 + w2 / 2, y2 + h2 / 2)
        d.line([c1, c2], fill=(40, 40, 40), width=4)
        # Simple triangular arrowhead at c2.
        import math
        dx, dy = c2[0] - c1[0], c2[1] - c1[1]
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        head_len, head_wid = 24, 14
        tip = c2
        left = (tip[0] - ux * head_len + uy * head_wid,
                tip[1] - uy * head_len - ux * head_wid)
        right = (tip[0] - ux * head_len - uy * head_wid,
                 tip[1] - uy * head_len + ux * head_wid)
        d.polygon([tip, left, right], fill=(40, 40, 40))

    # Edges: match the Architecture Component Descriptions in v1.
    arrow("Wearable Sensor Node", "Gateway Hub")
    arrow("Gateway Hub",          "Edge Compute Node")
    arrow("Edge Compute Node",    "Alert Dispatcher")
    arrow("Alert Dispatcher",     "Cloud Sync Service")
    arrow("Cloud Sync Service",   "Audit Logger")
    arrow("Cloud Sync Service",   "Clinician Dashboard")

    d.text((40, _ARCH_IMG_H - 36),
           "Figure 1. SmartHealth architecture (synthetic test fixture).",
           fill=(60, 60, 60), font=small_font)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def draw_architecture_diagram_v2(page: fitz.Page, y: float) -> float:
    """Place the raster architecture diagram on `page`. Uses
    page.insert_image, which creates an embedded raster image object
    that DiagramDetector.detect_diagrams() can see via page.get_images()."""
    y = write_heading(page, y, "6. System Architecture")
    page.insert_text(
        (MARGIN_X, y + 12),
        "Figure 1. SmartHealth architecture. Component labels here match "
        "section 7 one-for-one.",
        fontsize=9, fontname=BODY_FONT, color=(0.4, 0.4, 0.4),
    )
    y += 18

    img_bytes = _render_architecture_png()
    # Reserve a rectangle that is NOT the full page (DiagramDetector drops
    # candidates that cover more than max_diagram_ratio of the page).
    img_rect = fitz.Rect(
        MARGIN_X, y + 6,
        PAGE_W - MARGIN_X, y + 6 + 340,
    )
    page.insert_image(img_rect, stream=img_bytes)
    return y + 6 + 340 + 8


# ──────────────────────────────────────────────────────────────────────────────
# Fixture builders
# ──────────────────────────────────────────────────────────────────────────────

def build_r0_v2() -> Path:
    doc = new_doc()
    page = add_text_page(doc)
    y = write_title_block(page, PROJECT_TITLE + "  —  v2")
    page, y = write_abstract(page, doc, y)
    page, y = write_problem_statement(page, doc, y)
    page, y = write_objectives(page, doc, y)
    page, y = write_literature_survey(page, doc, y, include_all=True)
    page, y = write_research_gap(page, doc, y)
    page, y = write_proposed_approach(page, doc, y)
    # References on a fresh page, line-by-line.
    ref_page = add_text_page(doc)
    _, _ = write_references_v2(ref_page, doc, MARGIN_Y)
    out = HERE / "synthetic_r0_complete_v2.pdf"
    doc.save(out)
    doc.close()
    return out


def build_r1_v2() -> Path:
    doc = new_doc()
    page = add_text_page(doc)
    y = write_title_block(page, PROJECT_TITLE + "  —  R1 Extension (v2)")
    page, y = write_abstract(page, doc, y)
    page, y = write_problem_statement(page, doc, y)
    page, y = write_objectives(page, doc, y)
    page, y = write_literature_survey(page, doc, y, include_all=True)
    page, y = write_research_gap(page, doc, y)
    page, y = write_proposed_approach(page, doc, y)

    # Architecture diagram as raster PNG.
    arch_page = add_text_page(doc)
    draw_architecture_diagram_v2(arch_page, MARGIN_Y)

    # Component descriptions, modules, mapping + methodology, references.
    comp_page = add_text_page(doc)
    write_architecture_components(comp_page, doc, MARGIN_Y)

    mod_page = add_text_page(doc)
    write_modules(mod_page, doc, MARGIN_Y)

    map_page = add_text_page(doc)
    _, y_map = write_module_mapping_table(map_page, doc, MARGIN_Y)
    write_methodology(map_page, doc, y_map + 12)

    ref_page = add_text_page(doc)
    write_references_v2(ref_page, doc, MARGIN_Y)

    out = HERE / "synthetic_r1_complete_v2.pdf"
    doc.save(out)
    doc.close()
    return out


def main() -> None:
    for fn, label in (
        (build_r0_v2, "synthetic_r0_complete_v2.pdf"),
        (build_r1_v2, "synthetic_r1_complete_v2.pdf"),
    ):
        path = fn()
        with fitz.open(path) as d:
            chars = sum(len(p.get_text()) for p in d)
            imgs = sum(len(p.get_images(full=True)) for p in d)
            print(f"{label:38s}  pages={d.page_count}  text_chars={chars}  "
                  f"embedded_images={imgs}")


if __name__ == "__main__":
    main()
