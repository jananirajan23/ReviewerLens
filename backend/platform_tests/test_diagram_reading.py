"""Reading component names from diagrams, and finding the text about them."""
from __future__ import annotations

import os
import shutil

import fitz
import numpy as np
import pytesseract
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.persistence import architecture_check as check
from app.persistence.diagram_labels import find_shapes, read_components, read_connections
from app.review import agent2_runner
from app.review.shared_document import SharedDocument
from app.services.pdf_ingestion import extract_document

needs_ocr = pytest.mark.skipif(not (os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")),
                               reason="Tesseract is not installed")
NAMES = ["Web Client", "API Gateway", "Order Service", "User Database"]


@pytest.fixture(autouse=True)
def tesseract(monkeypatch):
    if path := os.environ.get("TESSERACT_CMD"):
        monkeypatch.setattr(pytesseract.pytesseract, "tesseract_cmd", path)


def _picture(names=NAMES, *, struck=False, group=False, fill="#dae8fc"):
    image = Image.new("RGB", (1200, 700), "white")
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(30)
    draw.text((60, 20), "Figure 3. Overview of the system. Arrows show data.", fill="black", font=font)
    if group:
        draw.rectangle((40, 100, 1160, 640), outline="black", width=3)
        draw.text((60, 110), "Cloud", fill="black", font=font)
    for index, name in enumerate(names):
        x, y = 90 + 560 * (index % 2), 190 + 240 * (index // 2)
        draw.rounded_rectangle((x, y, x + 400, y + 130), 18, fill=fill, outline="black", width=3)
        draw.text((x + 200, y + 65), name, fill="#101060", font=font, anchor="mm")
    if struck:
        draw.line((290, 255, 850, 255), fill="#303030", width=3)
    return np.array(image)


@needs_ocr
@pytest.mark.parametrize("options", [{}, {"group": True}, {"fill": "white"}])
def test_each_shape_gives_one_name_and_captions_none(options):
    assert [name for name, _, _ in read_components(_picture(**options))] == NAMES


@needs_ocr
def test_a_line_through_the_names_does_not_hide_them():
    found = [name for name, _, _ in read_components(_picture(struck=True))]
    assert len(found) == 4 and found[2:] == NAMES[2:]
    assert "Client" in found[0] or "Web" in found[0]


def test_arrows_join_the_right_shapes():
    picture = _picture()
    image = Image.fromarray(picture)
    draw = ImageDraw.Draw(image)
    draw.line((490, 255, 650, 255), fill="black", width=3)          # Web Client -> API Gateway
    draw.polygon(((650, 255), (628, 243), (628, 267)), fill="black")
    draw.line((290, 320, 290, 430), fill="black", width=3)          # Web Client - Order Service
    boxes = [(90, 190, 400, 130), (650, 190, 400, 130), (90, 430, 400, 130), (650, 430, 400, 130)]
    assert sorted(read_connections(np.array(image), boxes)) == [(0, 1, True), (0, 2, False)]
    draw.line((490, 330, 650, 425), fill="black", width=3)
    draw.line((490, 425, 650, 330), fill="black", width=3)          # crossing lines are left out
    assert len(read_connections(np.array(image), boxes)) == 2


def test_blank_pictures_have_no_shapes():
    assert find_shapes(np.full((300, 400, 3), 255, np.uint8)) == []


@needs_ocr
def test_extractor_replaces_the_phase1_reading_only_with_clear_shapes(monkeypatch):
    extractor = check.ShapeExtractor(tesseract_cmd=os.environ.get("TESSERACT_CMD"))
    components, connections = extractor.extract(_picture())
    assert [c.raw_text for c in components] == NAMES and components[0].visual_region == "middle-left"
    assert connections == []
    monkeypatch.setattr(check.ArchitectureExtractor, "extract", lambda self, image, page: "phase 1")
    assert extractor.extract(np.full((300, 400, 3), 255, np.uint8)) == "phase 1"


def _shared(*pages):
    document = fitz.open()
    for lines in pages:
        page, y = document.new_page(), 60
        for line in lines:
            heading = line.startswith("#")
            page.insert_text((60, y), line.lstrip("# "), fontsize=16 if heading else 11, fontname="hebo" if heading else "helv")
            y += 26
    data = document.tobytes()
    return SharedDocument(data, "r.pdf", extract_document(data, "r.pdf"), None)


FRONT = ["# Abstract", *["This opening page says nothing about how the system is built." for _ in range(20)]]


def test_the_ai_gets_the_architecture_section_of_a_long_report(monkeypatch):
    shared = _shared(*[FRONT] * 10, ["# 4. System Architecture", *["The gateway forwards orders to the order service." for _ in range(8)],
                                     "# 5. Modules", "M1. Orders", "# 6. Testing", "Not relevant."])
    seen = []
    monkeypatch.setattr(agent2_runner, "_av_sync_pipeline", lambda given, client: seen.append(given.extracted.extracted_text))
    agent2_runner._av_sync_pipeline(check._focused(shared), None)
    assert seen[0].startswith("4. System Architecture") and "M1. Orders" in seen[0]
    assert "opening page" not in seen[0] and "Not relevant" not in seen[0]
    assert "opening page" in shared.extracted.extracted_text  # the original is untouched


def test_reports_without_such_headings_are_sent_whole():
    shared = _shared(FRONT)
    assert check._focused(shared) is shared
