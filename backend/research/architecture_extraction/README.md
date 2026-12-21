# Architecture Diagram Extraction - Feasibility Study

**IMPORTANT**: This is a research prototype to evaluate the feasibility of extracting structural information from architecture diagrams. This is NOT the production Agent 2 implementation.

## Purpose

Determine whether we can reliably extract:
1. Text labels with bounding boxes
2. Visual component shapes
3. Connecting lines and arrows
4. Component-to-component relationships
5. Preliminary architectural graph

## Prerequisites

### 1. Install Tesseract OCR
- **Windows**: Download from [UB-Mannheim Tesseract](https://github.com/UB-Mannheim/tesseract/wiki)
- Add to PATH: `C:\Program Files\Tesseract-OCR`
- Verify: `tesseract --version`

### 2. Install Poppler (for PDF support)
- **Windows**: Download from [poppler-windows](https://github.com/oschwartz10612/poppler-windows/releases/)
- Extract and add `bin` folder to PATH
- Verify: `pdfinfo -v`

### 3. Install Python Dependencies
```bash
cd backend/research/architecture_extraction
pip install -r requirements_research.txt
```

## Usage

```bash
python run_feasibility_study.py
```

This will:
1. Process all test diagrams in `architecture diagrams/` folder
2. Extract components, connectors, and relationships
3. Generate annotated debug images in `output/annotated/`
4. Output JSON structures in `output/json/`
5. Create a feasibility report in `output/feasibility_report.md`

## Test Diagrams

1. `01_simple_3component.png` - Basic 3-component flow
2. `02_three_layer.png` - Three-layer architecture
3. `03_complex_multiconnected.png` - Complex multi-connection diagram
4. `04_crossing_connectors.png` - Connectors that cross
5. `05_nested_containers.png` - Nested container hierarchy
6. `06_many_to_one.png` - Multiple sources to single target
7. `07_one_to_many.png` - Single source to multiple targets
8. `08_db_external_services.png` - Database and external services
9. `09_poor_quality.png` - Low quality image test
10. `10_multipage_arch.pdf` - Multi-page PDF document
11. `Plain Complex.png` - Complex unstructured diagram

## Output Structure

```
output/
├── annotated/           # Visual debugging images
│   ├── 01_simple_3component_annotated.png
│   └── ...
├── json/                # Extracted structures
│   ├── 01_simple_3component.json
│   └── ...
└── feasibility_report.md
```

## What This Is NOT

- This is NOT Agent 2 implementation
- This does NOT include LLM reasoning
- This does NOT include structural validation
- This does NOT modify Agent 1
- This is ONLY for evaluating extraction feasibility
