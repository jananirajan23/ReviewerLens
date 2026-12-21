# PDF Section Extraction — Data Requirements

**Document Version:** 1.0  
**Last Updated:** Phase -1 completion  
**Purpose:** Define the expected structure, format, and content requirements for each section extracted from student project proposal PDFs.

---

## Overview

ReviewerLens Agent 1 extracts **7 primary sections** from uploaded PDF project proposals:

1. **Title**
2. **Problem Statement**
3. **Objectives**
4. **Proposed Approach**
5. **Literature Survey**
6. **Research Gap** *(added Phase -1)*
7. **References**

This document specifies the structural and content expectations for each section based on the current extraction implementation (`project_context_extractor.py`, `agent1.py`).

---

## Section 1: Title

### Purpose
Identifies the project name or title.

### Heading Variants Recognized
- "Title"
- "Project Title"
- "Project Name"
- Case-insensitive matching

### Extraction Logic
- **Primary:** Extracts text between a recognized Title heading and the next major section heading.
- **Fallback:** If no Title heading is found, infers from the first substantial line of text.

### Expected Content
- A concise project name or descriptive title
- Typically 5-20 words
- May include technology names, domain focus, or purpose

### Status Values
- `EXTRACTED`: Title heading found and content extracted
- `INFERRED`: No heading found, title inferred from first line
- `MISSING`: No title or first line available

### Student PDF Requirements
- **Recommended:** Include explicit "Title" or "Project Title" heading
- **Acceptable:** Title as first line of document without heading
- **Format:** Plain text, bold heading preferred

---

## Section 2: Problem Statement

### Purpose
Describes the problem or challenge the project addresses.

### Heading Variants Recognized
- "Problem Statement"
- "Problem"
- "Problem Title"
- "Problem Definition"
- "Problem Description"
- Case-insensitive matching

### Extraction Logic
Extracts text between a recognized Problem heading and the next major section heading (typically Objectives).

### Expected Content
- Clear description of the problem domain
- Context about why the problem matters
- Current limitations or gaps in existing solutions
- Typically 50-300 words

### Status Values
- `EXTRACTED`: Problem heading found and content extracted
- `INFERRED`: Problem content inferred from context
- `MISSING`: No problem statement found

### Student PDF Requirements
- **Required:** Explicit "Problem Statement" heading strongly recommended
- **Format:** Paragraph form, multiple paragraphs acceptable
- **Avoid:** Mixing problem statement with objectives or approach sections

---

## Section 3: Objectives

### Purpose
Lists the specific goals or objectives of the project.

### Heading Variants Recognized
- "Objectives"
- "Project Objectives"
- "Goals"
- "Aims and Objectives"
- Case-insensitive matching

### Extraction Logic
Extracts text between a recognized Objectives heading and the next major section heading (typically Proposed Approach).

### Expected Content
- Numbered or bulleted list preferred
- 3-7 specific, measurable objectives typical
- Each objective should be clear and actionable
- May be in list format or paragraph form

### Status Values
- `EXTRACTED`: Objectives heading found and content extracted
- `INFERRED`: Objectives inferred from other sections
- `MISSING`: No objectives found

### Student PDF Requirements
- **Required:** Explicit "Objectives" heading strongly recommended
- **Format:** Numbered list preferred (e.g., "1. Build X", "2. Implement Y")
- **Clarity:** Each objective should be distinct and specific

---

## Section 4: Proposed Approach

### Purpose
Describes the methodology, architecture, or approach to solving the problem.

### Heading Variants Recognized
- "Proposed Approach"
- "Approach"
- "Methodology"
- "Proposed Methodology"
- "Implementation Approach"
- "Technical Approach"
- Case-insensitive matching

### Extraction Logic
Extracts text between a recognized Approach heading and the next major section heading (typically Literature Survey).

### Expected Content
- Technical architecture or design overview
- Technologies, frameworks, or tools to be used
- Development methodology (Agile, iterative, etc.)
- System components or modules
- Typically 100-400 words

### Status Values
- `EXTRACTED`: Approach heading found and content extracted
- `INFERRED`: Approach content inferred from other sections
- `MISSING`: No approach found

### Student PDF Requirements
- **Required:** Explicit "Proposed Approach" or "Methodology" heading strongly recommended
- **Format:** Paragraph form, may include diagrams (extracted as text)
- **Content:** Should describe technical stack, architecture, or development process

---

## Section 5: Literature Survey

### Purpose
Reviews existing research, tools, or systems related to the project.

### Heading Variants Recognized
- "Literature Survey"
- "Literature Review"
- "Related Work"
- "Background"
- "Existing Systems"
- "Survey of Literature"
- Case-insensitive matching

### Extraction Logic
Extracts text between a recognized Literature heading and the next major section heading (typically Research Gap or References).

### Expected Content
- Summary of relevant prior research or systems
- Citations to papers, tools, or systems (in-text citations)
- Comparison of existing approaches
- Identification of what has been done before
- Typically 200-600 words

### Status Values
- `EXTRACTED`: Literature heading found and content extracted
- `INFERRED`: Literature content inferred from context
- `MISSING`: No literature survey found

### Student PDF Requirements
- **Required:** Explicit "Literature Survey" or "Related Work" heading strongly recommended
- **Format:** Paragraph form with in-text citations
- **Content:** Should reference specific papers, systems, or tools
- **Avoid:** Mixing literature survey with research gap section

---

## Section 6: Research Gap

### Purpose
Identifies what is missing or inadequate in existing work that the project will address.

### Heading Variants Recognized
- "Research Gap"
- "Gap in Existing Work"
- "Identified Gap"
- "Gap Analysis"
- "Research Gap Identified"
- "Gap"
- "Gaps in Literature"
- "Problem Gap"
- "Current Gaps"
- Case-insensitive matching

### Extraction Logic
Extracts text between a recognized Research Gap heading and the next major section heading (typically References).

### Expected Content
- Explicit statement of what is missing in existing work
- Connection between literature survey and project objectives
- Clear articulation of the novel contribution
- Typically 50-200 words

### Status Values
- `EXTRACTED`: Research Gap heading found and content extracted
- `MISSING`: No explicit Research Gap section found

### Student PDF Requirements
- **Recommended:** Explicit "Research Gap" heading
- **Format:** Paragraph form, 1-3 paragraphs typical
- **Content:** Should clearly state what existing work does not address
- **Avoid:** Generic statements; be specific about the gap

### Notes
- **Added in Phase -1** as first-class extracted field
- Distinct from Literature Survey (which describes what exists)
- Form field input takes precedence over PDF extraction

---

## Section 7: References

### Purpose
Lists all cited papers, books, tools, or resources.

### Heading Variants Recognized
- "References"
- "Bibliography"
- Case-insensitive matching

### Extraction Logic
- Identifies References section by heading
- Extracts individual reference entries using regex patterns
- Expects numbered references: `[1]`, `[2]`, etc.
- Splits entries on numbered markers

### Expected Content
- List of references in IEEE, APA, or similar format
- Each reference should include: Author(s), Year, Title, Venue/Publisher
- Numbered sequentially starting from [1]
- Typically 5-20 references

### Status Values
- Determined by count of extracted references
- Empty list indicates no references found

### Student PDF Requirements
- **Required:** Explicit "References" heading
- **Format:** Numbered list with `[1]`, `[2]`, etc.
- **Avoid:** Unnumbered references or bullet points
- **Avoid:** Page splits that insert blank lines between references
- **Content:** Follow standard citation format (IEEE, APA, or MLA)

### Known Limitations
- Page splits may disrupt reference extraction if blank lines separate entries
- Very short reference entries may not be detected
- Non-standard numbering formats may fail

---

## Boundary Detection

### Cross-Section Bleed
The extractor identifies sections by locating start and end markers (headings). Content between headings is assigned to the preceding section.

### Critical Boundary Rules
1. **Title → Problem Statement:** Title must not include Problem Statement content
2. **Problem Statement → Objectives:** Problem must not include Objectives content
3. **Objectives → Proposed Approach:** Objectives must not bleed into Approach
4. **Proposed Approach → Literature Survey:** Approach must stop before Literature
5. **Literature Survey → Research Gap:** Literature must not include Research Gap content
6. **Research Gap → References:** Research Gap must stop before References section

### Student PDF Requirements
- **Use clear section headings** for all major sections
- **Avoid long paragraphs without headings** — this causes bleed
- **Use consistent heading styles** (bold, larger font) for visual distinction
- **Do not mix sections** — keep each section's content distinct

---

## Heading Format Recommendations

### Preferred Heading Styles
- **Bold text** (e.g., **Problem Statement**)
- Slightly larger font size
- Standalone line (heading on its own line)
- Optional: Title Case or UPPERCASE

### Acceptable Variations
- Numbered headings (e.g., "1. Title", "2. Problem Statement")
- Headings with colons (e.g., "Objectives:", "References:")
- Case variations (e.g., "objectives", "LITERATURE SURVEY")

### Not Recommended
- Inline headings (heading in the same paragraph as content)
- Very short headings that may be ambiguous (e.g., "Gap", "Refs")
- Non-standard heading names not in the recognized variants list

---

## Multi-Page Documents

### Page Splits
- Content may span multiple pages
- Extractor concatenates all pages into a single text stream
- Page breaks are represented as newlines

### Known Issues with Page Splits
- **Blank lines** inserted at page boundaries may disrupt reference extraction
- **Headers/footers** on each page may introduce noise
- **Hyphenated words** at line breaks may cause extraction artifacts

### Student PDF Requirements
- **Minimize page headers/footers** during PDF generation
- **Avoid breaking references** across pages if possible
- **Use continuous text flow** without excessive blank lines

---

## Missing or Optional Sections

### Required Sections
The following sections are strongly recommended for successful extraction:
1. Title (or clear first line)
2. Problem Statement
3. Objectives
4. Proposed Approach
5. References

### Optional Sections
The following sections are optional but recommended:
6. Literature Survey
7. Research Gap

### Handling Missing Sections
- Extractor assigns `MISSING` or `INFERRED` status
- Downstream analysis may have reduced quality if sections are missing
- Agent 1 can still generate recommendations but with lower confidence

---

## PDF Structure Requirements Summary

### Minimum Viable PDF Structure
```
Title or Project Name

Problem Statement
[problem description]

Objectives
1. [objective 1]
2. [objective 2]

Proposed Approach
[methodology description]

References
[1] [citation]
[2] [citation]
```

### Recommended Full PDF Structure
```
Title
[project title]

Problem Statement
[problem description]

Objectives
1. [objective 1]
2. [objective 2]
...

Proposed Approach
[methodology and architecture]

Literature Survey
[review of existing work with citations]

Research Gap
[identification of what is missing]

References
[1] [full citation]
[2] [full citation]
...
```

---

## Validation Checklist for Students

Before uploading a PDF to ReviewerLens, verify:

- [ ] All section headings use **bold text** or clearly larger font
- [ ] Each section has its own dedicated heading (not inline)
- [ ] References are **numbered** with `[1]`, `[2]`, etc.
- [ ] No excessive blank lines between references
- [ ] All citations in Literature Survey appear in References
- [ ] Research Gap (if included) is a separate section after Literature Survey
- [ ] Title is either explicitly labeled or appears as the first line
- [ ] PDF text is selectable (not scanned image-only PDF)

---

## References to Related Documentation

- **Extractor Implementation:** `backend/app/services/project_context_extractor.py`
- **Agent 1 Integration:** `backend/app/api/agent1.py`
- **Schema Definitions:** `backend/app/schemas/extraction.py`
- **Test Suite:** `backend/tests/test_phase_neg1_extraction.py`
- **Phase -1 Summary:** `docs/PHASE_NEG1_SUMMARY.md`

