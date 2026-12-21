# Architecture Diagram Verification Study

## Purpose

**Research Question**: Can OCR + classical computer vision verify architecture diagrams against paper descriptions?

This is **NOT** about perfect diagram reconstruction. This is about **verification** - detecting:
- Missing components
- Extra components  
- Relationship inconsistencies
- Component naming variations

## Key Difference from Baseline Experiment

**Baseline (Experiment 1)**:
- Goal: Full architecture reconstruction
- Result: Quality 0.31/1.00, 0 connectors detected
- Conclusion: NOT feasible for reconstruction

**This Study (Experiment 2)**:
- Goal: Diagram-text consistency verification
- Focus: Sufficient evidence for verification, not perfect extraction
- Approach: Verification-oriented OCR + CV + spatial reasoning

## Strict Constraints

NO Vision-Language Models:
- ❌ NO GPT-4V/GPT-4o Vision
- ❌ NO Claude Vision
- ❌ NO Gemini Vision
- ❌ NO multimodal LLM APIs

ONLY local/classical tools:
- ✅ Tesseract OCR
- ✅ OpenCV
- ✅ NumPy, Pillow
- ✅ Rule-based text processing

## Pipeline

```
Paper PDF/Text  +  Diagram Image
        |               |
        |           OCR + CV
        |               |
   Architecture    Diagram
   Claims          Elements
        |               |
        +-------+-------+
                |
         Verification
                |
    +-----------+-----------+
    |           |           |
 Missing      Extra    Relationship
Components  Components  Inconsistency
```

## Outputs

```
verification/
├── code/          # Verification modules
├── tests/         # Automated tests
├── output/        # Results
│   ├── json/
│   ├── annotated/
│   └── comparison/
├── verification_feasibility_report.md
└── VERIFICATION_STUDY_COMPLETE.md
```

## Key Principles

1. **Evidence-based**: Every finding traceable to evidence
2. **Confidence-aware**: Mark uncertain detections appropriately
3. **No false certainty**: Distinguish "not detected" from "absent"
4. **Research quality**: Quantitative evaluation with ground truth

## Status

🔄 IN PROGRESS
