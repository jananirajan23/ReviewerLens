# Experiment 3: Hybrid OCR/CV + Text-LLM Verification

## Research Question

**Can OCR + classical computer vision extract sufficient structured evidence for a text-based LLM to perform meaningful architecture diagram verification?**

## Approach

This experiment tests a novel two-layer architecture:

```
┌──────────────────────────────────┐
│  Visual Extraction Layer         │
│  (OCR + Classical CV)            │
│                                  │
│  • Enhanced OCR preprocessing    │
│  • Region-based OCR              │
│  • Shape detection               │
│  • Connector detection           │
│                                  │
│  Output: Structured Evidence     │
└──────────────────────────────────┘
                │
                ├── Component labels
                ├── Bounding boxes
                ├── Confidence scores
                ├── Connectivity info
                │
                ▼
┌──────────────────────────────────┐
│  Semantic Reasoning Layer        │
│  (Text-based LLM)                │
│                                  │
│  • Component matching            │
│  • Inconsistency detection       │
│  • Uncertainty handling          │
│                                  │
│  Output: Verification Report     │
└──────────────────────────────────┘
```

## Key Constraints

1. **NO Vision-Language Models** - LLM receives only structured text/JSON
2. **NO image input to LLM** - Complete separation of visual and semantic layers
3. **Uncertainty preservation** - Low-confidence evidence marked as such
4. **Partial evidence acceptable** - Test if incomplete extraction still helps

## Directory Structure

```
hybrid_verification/
├── code/
│   ├── models.py                # Data structures
│   ├── ocr_enhanced.py         # Enhanced OCR with preprocessing
│   ├── region_ocr.py           # Region-based OCR
│   ├── visual_extractor.py     # Complete visual extraction
│   ├── evidence_builder.py     # Build structured JSON
│   ├── llm_verifier.py         # LLM verification logic
│   ├── hybrid_pipeline.py      # End-to-end pipeline
│   └── run_hybrid_study.py     # Main experiment runner
├── tests/
│   └── test_ocr_preprocessing.py
├── output/
│   ├── extracted/               # Structured evidence JSON
│   ├── annotated/              # Debug visualizations
│   ├── llm_results/            # LLM verification outputs
│   └── comparisons/            # Ablation study results
├── README.md
├── hybrid_verification_feasibility_report.md
└── HYBRID_STUDY_COMPLETE.md
```

## Improvements Over Previous Experiments

### vs Experiment 1 (Baseline CV)
- **Enhanced OCR**: Multiple preprocessing strategies
- **Region-based OCR**: Extract text from bounded regions
- **Keep unlabeled components**: Provide as uncertain evidence
- **LLM reasoning**: Semantic matching instead of rule-based

### vs Experiment 2 (CV Verification)
- **Better OCR**: Preprocessing + region extraction
- **Uncertainty handling**: Low-confidence evidence still useful
- **LLM flexibility**: Can work with partial evidence
- **Separate failure analysis**: Extraction vs reasoning errors

## Test Dataset

Reuses 5 ground truth diagrams from Experiment 2:
1. `01_simple_3component` - Simple consistent case
2. `02_three_layer` - Complex multi-component
3. `03_complex_multiconnected` - Missing component scenario
4. `06_many_to_one` - Extra component scenario
5. `09_poor_quality` - OCR challenge case

## Evaluation Plan

### Stage A: Extraction Quality
- OCR text detection (precision/recall)
- Component detection (labeled vs unlabeled)
- Connector detection (even low confidence)

### Stage B: Verification Quality
- Component matching accuracy
- Verification status accuracy
- Uncertainty handling quality

### Stage C: Ablation Study
Compare 5 configurations:
1. Paper text only
2. + Components (no positions)
3. + Positions (spatial info)
4. + Connections (relationships)
5. Full structured evidence

## Success Criteria

**Minimum (Promising):**
- OCR improvement: >50% text detection (baseline ~33%)
- Labeled components: ≥2 per diagram (baseline 0-3)
- Verification accuracy: ≥60% (baseline 40%)

**Ideal:**
- OCR: ≥70% text detection
- Components: ≥4 labeled per diagram
- Verification: ≥80% accuracy

## Running the Experiment

```bash
cd backend/research/architecture_extraction/hybrid_verification/code
python run_hybrid_study.py
```

## Status

- [x] Assessment complete
- [ ] Enhanced OCR implemented
- [ ] Region-based OCR implemented
- [ ] Visual extractor complete
- [ ] LLM verifier complete
- [ ] Full pipeline tested
- [ ] Evaluation complete
- [ ] Report generated

## Research Hypothesis

> Even if OCR and classical computer vision cannot fully understand an architecture diagram, they can extract enough reliable textual, spatial, and connectivity evidence for a text-based LLM to perform meaningful architecture-diagram verification.

This experiment will definitively answer whether this hypothesis holds.
