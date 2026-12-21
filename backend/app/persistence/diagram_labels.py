"""Reads component names from an architecture diagram, one shape at a time.

The Phase 1 reader recognises text over the whole picture, so captions and
single words count as components, and a line drawn through a name spoils it.
Here every closed shape is cut out, lines crossing it are removed, and its
text becomes one component.
"""
from __future__ import annotations

import re

import cv2
import numpy as np
import pytesseract

Box = tuple[int, int, int, int]  # x, y, width, height


def _overlap(a: Box, b: Box) -> float:
    """Intersection as a share of the smaller box."""
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(width, 0) * max(height, 0) / min(a[2] * a[3], b[2] * b[3])


def _is_piece(inner: Box, outer: Box) -> bool:
    """Whether ``inner`` is a part cut off by a line or curve, not a shape
    placed inside: it lies against two or more sides of ``outer``."""
    tolerance = max(4, 0.06 * min(outer[2], outer[3]))
    return sum((
        abs(inner[0] - outer[0]) <= tolerance, abs(inner[1] - outer[1]) <= tolerance,
        abs(inner[0] + inner[2] - outer[0] - outer[2]) <= tolerance,
        abs(inner[1] + inner[3] - outer[1] - outer[3]) <= tolerance)) >= 2


def find_shapes(image: np.ndarray) -> list[Box]:
    """Closed shapes that can hold a name, without the containers around them."""
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    masks = []
    # Outlined shapes: areas enclosed by dark lines.
    dark = cv2.adaptiveThreshold(cv2.GaussianBlur(gray, (3, 3), 0), 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                 cv2.THRESH_BINARY_INV, 31, 12)
    masks.append(cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)))
    # Filled shapes: areas of one colour, closed over the text and lines on them.
    smooth = cv2.medianBlur(image, 5)
    colours, counts = np.unique((smooth // 12).reshape(-1, 3), axis=0, return_counts=True)
    background = colours[counts.argmax()]
    kernel = np.ones((max(7, width // 110),) * 2, np.uint8)
    for colour, count in zip(colours, counts):
        if count > 0.002 * width * height and np.abs(colour.astype(int) - background).max() > 0 and colour.max() * 12 > 130:
            close = (np.abs((smooth // 12).astype(int) - colour).max(axis=2) <= 1).astype(np.uint8) * 255
            masks.append(cv2.morphologyEx(close, cv2.MORPH_CLOSE, kernel))

    found: list[Box] = []
    for mask in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if (w >= 0.035 * width and h >= 0.03 * height and h >= 16 and w * h <= 0.4 * width * height
                    and 0.4 <= w / h <= 14 and cv2.contourArea(contour) >= 0.72 * w * h
                    # A deep notch means neighbours joined by a line, not one shape.
                    and cv2.contourArea(contour) >= 0.86 * cv2.contourArea(cv2.convexHull(contour))):
                found.append((x, y, w, h))
    found.sort(key=lambda b: b[2] * b[3], reverse=True)
    shapes: list[Box] = []
    for box in found:  # largest first
        if not any(_overlap(box, kept) > 0.8 and (
                box[2] * box[3] > 0.55 * kept[2] * kept[3] or _is_piece(box, kept)) for kept in shapes):
            shapes.append(box)
    return shapes


def _without_border(ink: np.ndarray) -> np.ndarray:
    """Drop what is attached to the edge: rounded corners, the curve of a
    database symbol, the stub of an arrow."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    height, width = ink.shape
    out = ink.copy()
    for index in range(1, count):
        x, y, w, h, _ = stats[index]
        at_side, at_end = x <= 1 or x + w >= width - 1, y <= 1 or y + h >= height - 1
        # A name can fill the whole width, so its first letter may touch the side.
        letter = 0.1 * height < h < 0.5 * height and w < 2 * h and 0.25 < (y + h / 2) / height < 0.75
        if at_end or (at_side and not letter):
            out[labels == index] = 0
    return out


def _crossing_lines(ink: np.ndarray) -> np.ndarray:
    """Strokes too long to belong to a letter. ``ink`` is white on black."""
    height, width = ink.shape
    lines = np.zeros_like(ink)
    for size in ((max(40, width // 5), 1), (1, max(40, int(height * 0.6)))):
        lines |= cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size))
    segments = cv2.HoughLinesP(ink, 1, np.pi / 360, 80, minLineLength=int(height * 0.8), maxLineGap=2)
    for x1, y1, x2, y2 in ([] if segments is None else segments[:, 0]):
        if min(abs(x2 - x1), abs(y2 - y1)) > 0.12 * height:  # the slanted ones
            cv2.line(lines, (int(x1), int(y1)), (int(x2), int(y2)), 255, 3)
    return cv2.dilate(lines, np.ones((3, 3), np.uint8)) if lines.any() else lines


def _read(ink: np.ndarray) -> tuple[str, float]:
    picture = cv2.copyMakeBorder(255 - ink, 25, 25, 25, 25, cv2.BORDER_CONSTANT, value=255)
    data = pytesseract.image_to_data(picture, config="--psm 6", output_type=pytesseract.Output.DICT)
    words = [(t.strip(), float(c)) for t, c in zip(data["text"], data["conf"])
             if float(c) >= 25 and re.search(r"[A-Za-z0-9&]", t)]
    if not words:
        return "", 0.0
    text = re.sub(r"^[^\w(]+|[^\w)]+$", "", " ".join(t for t, _ in words))
    return text, sum(c * len(t) for t, c in words) / sum(len(t) for t, _ in words)


def _ink(gray: np.ndarray) -> np.ndarray:
    return cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]


def read_label(image: np.ndarray, box: Box) -> tuple[str, float]:
    """(text, confidence 0-100) of one shape."""
    x, y, w, h = box
    inset = max(2, int(min(w, h) * 0.05))
    colour = image[y + inset:y + h - inset, x + inset:x + w - inset]
    if min(colour.shape[:2]) < 8:
        return "", 0.0
    scale = min(6.0, max(1.0, 200 / colour.shape[0]))
    colour = cv2.resize(colour, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    crop = cv2.cvtColor(colour, cv2.COLOR_RGB2GRAY)
    if np.median(crop) < 110:
        crop = 255 - crop  # light text on a dark shape
    ink = _ink(crop)
    variants = [_without_border(ink)]
    lines = _crossing_lines(ink)
    if lines.any():
        core = cv2.erode(lines, np.ones((5, 5), np.uint8)) & ink
        if core.any():  # lines and letters often differ in colour
            line_colour = np.median(colour[core > 0], axis=0)
            letters = ink.copy()
            letters[np.abs(colour.astype(int) - line_colour).max(axis=2) < 22] = 0
            letters = cv2.morphologyEx(letters, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            variants.append(_without_border(cv2.morphologyEx(letters, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))))
        thickness = int(np.count_nonzero(lines) / max(1, np.count_nonzero(lines.any(axis=0)))) + 3
        kept = cv2.bitwise_and(ink, cv2.bitwise_not(lines))
        mended = kept | (cv2.morphologyEx(kept, cv2.MORPH_CLOSE, np.ones((min(thickness, 25), 1), np.uint8)) & lines)
        variants += [_without_border(mended), _without_border(_ink(cv2.inpaint(crop, lines, 5, cv2.INPAINT_TELEA)))]
    readings = [_read(v) for v in variants if np.count_nonzero(v)]
    # Prefer the reading that recovers the most text with confidence.
    return max(readings, key=lambda r: r[1] * min(len(re.sub(r"\W", "", r[0])), 12) ** 0.5, default=("", 0.0))


def read_components(image: np.ndarray) -> list[tuple[str, float, Box]]:
    """(name, confidence 0-1, box) of the labelled shapes, in reading order."""
    shapes = find_shapes(image)
    # A shape that holds others is a layer or a group, not a component.
    inner = [b for b in shapes if not any(
        other is not b and other[2] * other[3] < 0.55 * b[2] * b[3] and _overlap(other, b) > 0.9
        and other[2] * other[3] > 0.02 * b[2] * b[3] for other in shapes)]
    out = []
    for box in inner:
        text, confidence = read_label(image, box)
        words = text.split()
        scraps = len(words) > 1 and all(len(word) == 1 for word in words)  # bits of lines
        if re.search(r"[A-Za-z]", text) and not scraps and len(text) <= 70 and confidence >= 35:
            out.append((text, confidence / 100, box))
    row = max(1, image.shape[0] // 12)
    return sorted(out, key=lambda c: (c[2][1] // row, c[2][0]))


def read_connections(image: np.ndarray, boxes: list[Box]) -> list[tuple[int, int, bool]]:
    """(from, to, directed) for each line that joins exactly two of the boxes.

    Lines that cross are one tangle and cannot be told apart, so they are left
    out: a missing connection misleads the AI less than a wrong one.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    ink = (gray < min(170, int(np.median(gray)) - 40)).astype(np.uint8) * 255
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    margin = 4
    for x, y, w, h in boxes:
        ink[max(0, y - margin):y + h + margin, max(0, x - margin):x + w + margin] = 0
    count, labels = cv2.connectedComponents(ink, connectivity=8)
    reach, touching = 6, {}
    for index, (x, y, w, h) in enumerate(boxes):
        x0, y0 = max(0, x - margin - reach), max(0, y - margin - reach)
        around = labels[y0:y + h + margin + reach, x0:x + w + margin + reach]
        for line in np.unique(around[around > 0]):
            touching.setdefault(int(line), []).append(index)
    out = []
    for line, ends in touching.items():
        if len(ends) != 2:
            continue
        ys, xs = np.nonzero(labels == line)
        near = []
        for index in ends:
            x, y, w, h = boxes[index]
            gap = np.maximum(np.maximum(x - xs, xs - x - w), np.maximum(y - ys, ys - y - h))
            near.append(int(np.count_nonzero(gap <= margin + 14)))
        # An arrow head has more ink than the plain end of the line.
        first, second = ends
        if near[0] > 1.4 * near[1]:
            first, second = second, first
        out.append((first, second, max(near) > 1.4 * max(1, min(near))))
    return out
