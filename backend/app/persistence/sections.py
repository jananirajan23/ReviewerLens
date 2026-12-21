"""Finds report sections whose headings are in the middle of a page.

The Phase 1 identifiers recognise a section only when its heading is near the
top of a PDF page, and end it only where a page begins with a heading. Most
reports run on, so their references or modules would be "missing". Here the
report is divided at its real headings (by font and numbering) and each
identifier is given one section at a time. When that finds nothing, the
original behaviour applies.
"""
from __future__ import annotations

import contextvars
import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from textwrap import shorten
from typing import Callable

import fitz

from app.review import shared_document
from app.review.section_identifiers import (
    architecture, conclusion, methodology, modules, references, results,
)
from app.review.section_identifiers._base import normalise_heading_line
from app.schemas.document import ExtractedDocument, PageContent
from app.schemas.extraction import SectionIdentificationResult
from app.services import project_context_extractor, section_identifier

logger = logging.getLogger(__name__)

_LITERATURE = set(section_identifier._HEADINGS)
_KNOWN = _LITERATURE | set(project_context_extractor._ALL_KNOWN_HEADINGS) | {
    alias.lower() for aliases in (
        architecture.ARCHITECTURE_ALIASES, conclusion.CONCLUSION_ALIASES,
        methodology.METHODOLOGY_ALIASES, modules.MODULES_ALIASES,
        references.REFERENCES_ALIASES, results.RESULTS_ALIASES,
    ) for alias in aliases
}
_NUMBER = re.compile(r"^(?:chapter\s+)?(\d+(?:\.\d+)*|[IVX]+(?=[.)]))[.)]?(?:\s+|$)", re.IGNORECASE)
_NUMBER_ONLY = re.compile(r"^(\d+(\.\d+)*|[IVX]+)[.)]?$")
_CHAPTER = re.compile(r"^chapter\s+(\d+|[ivx]+)\b", re.IGNORECASE)
_CONTENTS_ENTRY = re.compile(r"\.{4,}|\s\d+$")


_MODULE = re.compile(
    r"^(?:module\s+)?M?(?P<number>\d+(?:\.\d+)*)(?P<mark>\s*[:.)\u2013\u2014\u00b7-])?\s+(?P<name>\S.*)$", re.IGNORECASE)
_BULLETS = r"[-*\u2022\u00b7\u25aa\u25cf\u25e6\u2013\uf0b7\uf0a7]"
_LIST_MARK = re.compile(rf"^(?:{_BULLETS}|M?\d+(?:\.\d+)*[.):]?)\s+", re.IGNORECASE)
_BULLET = re.compile(rf"^{_BULLETS}\s+")
_LONE_MARK = re.compile(rf"^(?:{_BULLETS}|M?\d+(?:\.\d+)*[.):]?)$", re.IGNORECASE)


@dataclass
class Section:
    headings: list[str]
    lines: list[str]
    start_page: int
    end_page: int
    emphasised: set[str] = field(default_factory=set)


@dataclass
class _Style:
    size: float
    bold: bool
    alone: bool  # not part of a table row or contents list; a number may stand to the left


def _styles(pdf_bytes: bytes) -> tuple[list[dict[str, list[_Style]]], float]:
    """Fonts of the lines, by page and text in reading order, and the body text size."""
    pages, sizes = [], Counter()
    with fitz.open(stream=pdf_bytes, filetype="pdf") as document:
        for page in document:
            lines = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    for span in spans:
                        sizes[round(span["size"], 1)] += len(span["text"])
                    lines.append(("".join(s["text"] for s in line["spans"]).strip(), line["bbox"], spans))
            styles = defaultdict(list)
            for text, box, spans in lines:
                middle = (box[1] + box[3]) / 2
                styles[text].append(_Style(
                    size=max(s["size"] for s in spans),
                    bold=all(s["flags"] & 16 or "bold" in s["font"].lower() for s in spans),
                    alone=not any(other[1] < middle < other[3]
                                  and (other[0] > box[0] or not _NUMBER_ONLY.match(other_text))
                                  for other_text, other, _ in lines if other is not box)))
            pages.append(styles)
    return pages, sizes.most_common(1)[0][0] if sizes else 0.0


def _emphasised(style: _Style, body_size: float) -> bool:
    return style.bold or style.size >= body_size * 1.1


def split_sections(document: ExtractedDocument, pdf_bytes: bytes) -> list[Section]:
    styles, body_size = _styles(pdf_bytes)
    # Some reports use one font throughout; only there is a number enough.
    has_fonts = any(
        normalise_heading_line(text) in _KNOWN and _emphasised(style, body_size) and style.alone
        for page in styles for text, found in page.items() for style in found)
    sections = [Section([], [], 1, 1)]
    depth, size, in_literature = 1, float("inf"), False

    for page, page_styles in zip(document.pages, styles):
        for raw in page.text.splitlines():
            text = raw.strip()
            style = page_styles[text].pop(0) if page_styles.get(text) else None
            current = sections[-1]
            is_heading = False
            if (style and style.alone and 0 < len(text) <= 80 and len(text.split()) <= 10
                    and text[-1] not in ".,;" and not (_CONTENTS_ENTRY.search(text) and not _CHAPTER.match(text))):
                number = _NUMBER.match(text)
                level = number.group(1).count(".") + 1 if number else None
                name = normalise_heading_line(text[number.end():] if number else text)
                emphasised = _emphasised(style, body_size)
                nested = in_literature and level is not None and level > depth
                if _CHAPTER.match(text) and emphasised:
                    is_heading = True
                elif name in _KNOWN and (emphasised or (level == 1 and not has_fonts)):
                    is_heading = not (nested and name in _LITERATURE)
                elif emphasised and style.size >= size - 0.3:
                    is_heading = level <= depth if level else style.size >= body_size * 1.1
                if is_heading:
                    depth, size, in_literature = level or 1, style.size, name in _LITERATURE
            if is_heading and (not current.headings or any(line.strip() for line in current.lines)):
                current = Section([text], [], page.page_number, page.page_number)
                sections.append(current)
            elif is_heading:  # "CHAPTER 3" directly followed by its title
                current.headings.append(text)
            else:
                current.lines.append(raw)
                if style and style.alone and _emphasised(style, body_size):
                    current.emphasised.add(text)
            if text:
                current.end_page = page.page_number
    return [s for s in sections if s.headings]


def _is_title(text: str) -> bool:
    return len(text.split()) <= 10 and text[0].isupper() and text[-1] not in ".,;"


def module_list(section: Section) -> str:
    """The section as one "M1. Name: description" line per module.

    The Phase 1 parser reads only some list styles: not "M1: Name",
    "Module 1: Name" or "4.1 Name", nor names that are just bold. It also
    takes every bullet inside a description for a module.
    """
    lines = []
    for line in filter(None, map(str.strip, section.lines)):
        if lines and _LONE_MARK.match(lines[-1]):  # PDFs often put the mark on its own line
            lines[-1] += " " + line
        elif lines and _LONE_MARK.match(line) and not _BULLET.match(line + " ") and re.search(r"[a-z,]$", lines[-1]):
            lines[-1] += " " + line  # a sentence that wraps before "M2." is not a new item
        else:
            lines.append(line)
    items = {}
    for index, line in enumerate(lines):
        match = _MODULE.match(line)
        if match and (match["mark"] or _is_title(match["name"])):
            items[index] = (match["number"].count("."), match["name"].strip(" \u00b7:\u2013\u2014-"))
    if items:
        top = min(level for level, _ in items.values())
        names = {index: name for index, (level, name) in items.items() if level == top}
    elif any(_BULLET.match(line) for line in lines):
        return "\n".join(_BULLET.sub("- ", line) for line in lines)
    else:
        names = {i: line for i, line in enumerate(lines) if line in section.emphasised and _is_title(line)}
    starts = [*names, len(lines)]
    out = lines[:starts[0]]
    for number, (start, end) in enumerate(zip(starts, starts[1:]), 1):
        # The alignment check sees only these lines, so keep the description.
        about = " ".join(_LIST_MARK.sub("", line) for line in lines[start + 1:end])
        out.append(f"M{number}. {names[start]}" + (f": {shorten(about, 240, placeholder=' ...')}" if about else ""))
    return "\n".join(_LIST_MARK.sub("", line) if i < starts[0] else line for i, line in enumerate(out))


def _identify(original: Callable, sections: list[Section], document: ExtractedDocument,
              **kwargs) -> SectionIdentificationResult:
    best = None
    for section in sections:
        text = "\n".join([*section.headings, *section.lines]).strip()
        page = PageContent(page_number=section.start_page, text=text, char_count=len(text), has_text=True)
        found = original(document.model_copy(update={"pages": [page], "extracted_text": text}))
        if (found.section_text and found.heading_found in section.headings
                and (best is None or len(found.section_text) > len(best.section_text))):
            update = {"end_page": section.end_page}
            if original is _identify_modules:
                update["section_text"] = module_list(section)
            best = found.model_copy(update=update)
    return best or original(document, **kwargs)


_identify_modules = shared_document.identify_modules
_sections: contextvars.ContextVar[list[Section] | None] = contextvars.ContextVar("sections", default=None)
_IDENTIFIERS = ("identify_literature", "identify_architecture", "identify_modules", "identify_methodology",
                "identify_results", "identify_conclusion", "identify_references_section")


_is_active: Callable[[], bool] = lambda: False


def install(active: Callable[[], bool]) -> None:
    """Use the divided report in SharedDocument.build whenever ``active()``."""
    global _is_active
    _is_active = active
    extract = shared_document.extract_document
    if getattr(extract, "_divides_sections", False):
        return

    def extract_document(pdf_bytes: bytes, filename: str) -> ExtractedDocument:
        document = extract(pdf_bytes, filename)
        found = None
        if _is_active():
            try:
                found = split_sections(document, pdf_bytes)
            except Exception:  # noqa: BLE001 - the original identification still works
                logger.warning("Could not divide the report into sections.", exc_info=True)
        _sections.set(found)
        return document
    extract_document._divides_sections = True
    shared_document.extract_document = extract_document

    for name in _IDENTIFIERS:
        def identify(document, *, _original=getattr(shared_document, name), **kwargs):
            sections = _sections.get()
            return _identify(_original, sections, document, **kwargs) if sections else _original(document, **kwargs)
        setattr(shared_document, name, identify)
