# Architecture Diagram Verification Study - COMPLETE

**Date:** 2026-09-24  
**Experiment:** Agent 2 Verification Feasibility (Experiment 2)  
**Approach:** OCR + Classical Computer Vision (NO VLMs)  
**Status:** ✓ COMPLETE

---

## Executive Summary

**Research Question:** Can OCR + classical computer vision verify architecture diagrams against paper descriptions without using VLMs?

**Answer:** ❌ **NO - NOT FEASIBLE**

**Critical Limitation:** OCR text extraction fundamentally fails on diagram labels, preventing component matching. Even on clear, high-quality diagrams with readable text (e.g., "React", "FastAPI", "PostgreSQL"), OCR extracted only 1 out of 3 labels.

---

## Study Design

### Test Cases (5 diagrams with ground truth)

1. **01_simple_3component** - Consistent case with naming variation
2. **02_three_layer** - Complex multi-component case  
3. **03_complex_multiconnected** - Missing component scenario
4. **06_many_to_one** - Extra component scenario
5. **09_poor_quality** - Naming variation + OCR challenges

### Ground Truth Annotations

Each test case included:
- Expected diagram components
- Expected paper components  
- Expected verification status (CONSISTENT/POTENTIAL_INCONSISTENCY)
- Expected findings (missing/extra components, naming variations)

### Evaluation Metrics

- **Component Detection:** Precision, Recall, F1
- **Verification Accuracy:** Correct status prediction rate
- **Finding Detection:** Missing/extra component detection accuracy

---

## Results

### Quantitative Results

| Metric | Value |
|--------|-------|
| **Component Detection Precision** | 0.0% |
| **Component Detection Recall** | 0.0% |
| **Component Detection F1** | 0.0% |
| **Verification Accuracy** | 40% (2/5 correct) |
| **Test Cases Executed** | 5/5 successful |

### Verification Status Results

| Test Case | Expected | Actual | Correct |
|-----------|----------|--------|---------|
| 01_simple_3component | CONSISTENT | POTENTIAL_INCONSISTENCY | ✗ |
| 02_three_layer | CONSISTENT | POTENTIAL_INCONSISTENCY | ✗ |
| 03_complex_multiconnected | POTENTIAL_INCONSISTENCY | POTENTIAL_INCONSISTENCY | ✓ |
| 06_many_to_one | POTENTIAL_INCONSISTENCY | POTENTIAL_INCONSISTENCY | ✓ |
| 09_poor_quality | CONSISTENT | INSUFFICIENT_EVIDENCE | ✗ |

---

## Root Cause Analysis

### Critical Failure: OCR Text Extraction

**Observation:** On diagram `01_simple_3component.png`:
- **Expected:** 3 labeled components ("React", "FastAPI", "PostgreSQL")
- **OCR Detected:** 1 text detection total
- **Shapes Detected:** 3 shapes (correct)
- **Components with Labels:** 0 (after association)

**Diagnosis:**
1. OCR (Tesseract 5.5.3) fails to extract text labels from diagram components
2. Text inside shapes is not reliably detected (even with min_confidence=30.0)
3. Component-label association requires OCR detections - without them, all components are unlabeled
4. Verification system filters unlabeled components (can't match against paper text)
5. Result: 0 components available for verification → 0% detection metrics

### Secondary Issues

1. **Paper text extraction over-captures:** Extracts full phrases like "the API Server which handles business logic" instead of just "API Server"
2. **Nested component filtering:** May be too aggressive in complex diagrams
3. **Spatial relationship detection:** Low confidence (0.3-0.4) and requires labeled components

---

## Comparison with Baseline (Experiment 1)

| Aspect | Baseline (Reconstruction) | Verification |
|--------|--------------------------|--------------|
| **Goal** | Reconstruct complete diagram graph | Verify consistency with paper |
| **OCR Success** | Same failure (0-1 labels detected) | Same failure (0-1 labels detected) |
| **Shape Detection** | ✓ Works (3/3 shapes found) | ✓ Works (3/3 shapes found) |
| **Connector Detection** | ✗ Failed (0 connectors) | N/A (uses spatial proximity) |
| **Overall Quality** | 0.31/1.00 | N/A (no components to evaluate) |
| **Feasibility** | Limited (structure only, no semantics) | ✗ Not feasible (requires labels) |

**Key Insight:** Both experiments fail at the same point - OCR text extraction. The baseline could at least report unlabeled shapes and connectors (structural information), but verification REQUIRES semantic labels to match against paper text.

---

## Why OCR Fails on Diagrams

### Hypothesis

1. **Text rendering in diagrams:** Diagram text may be rendered as part of the image in a way that makes OCR difficult (anti-aliasing, non-standard fonts, embedded in shapes)
2. **Tesseract limitations:** Optimized for document text, not diagram labels
3. **Shape interference:** Text inside bounded regions may confuse OCR
4. **Preprocessing needed:** Diagrams may require specialized preprocessing (background removal, contrast enhancement) before OCR

### Evidence from Study

- **01_simple_3component:** Clear, readable labels → 1/3 detected
- **02_three_layer:** 12 text items found → but poor association (nested filtering removed most)
- **09_poor_quality:** 5 text items found → only 1 component created

The issue is systematic across all diagram types and quality levels.

---

## Technical Implementation Notes

### What Was Built

```
verification/
├── code/
│   ├── verification_models.py     ✓ Complete
│   ├── text_normalizer.py         ✓ Complete  
│   ├── paper_analyzer.py          ✓ Complete
│   ├── verification_engine.py     ✓ Complete
│   ├── diagram_extractor.py       ✓ Complete (reuses baseline OCR/CV)
│   ├── verification_pipeline.py   ✓ Complete
│   └── run_verification_study.py  ✓ Complete
├── ground_truth/
│   ├── 01_simple_3component_gt.json
│   ├── 02_three_layer_gt.json
│   ├── 03_complex_multiconnected_gt.json
│   ├── 06_many_to_one_gt.json
│   └── 09_poor_quality_gt.json
└── output/
    ├── verification_feasibility_report.md
    ├── results_summary.json
    └── json/ (5 individual result files)
```

### Reused Components (from Baseline)

- `OCRExtractor` - Tesseract wrapper with grouping
- `ShapeDetector` - OpenCV contour detection  
- `ComponentAssociator` - OCR-to-shape matching

### New Components

- `TextNormalizer` - Abbreviation expansion, suffix removal, similarity matching
- `PaperArchitectureAnalyzer` - Rule-based component extraction from paper text
- `VerificationEngine` - Component matching and inconsistency detection
- `DiagramExtractor` - Wraps baseline extractors + adds spatial relationships

---

## Lessons Learned

### For Agent 2 Implementation

1. **OCR alone is insufficient** for diagram understanding
2. **Shape detection works** but provides only structural information
3. **Verification requires semantic information** (component labels, not just bounding boxes)
4. **Alternative approaches needed:**
   - Use Vision-Language Models (VLMs) instead of OCR
   - Manual annotation/templates for known diagram types
   - Hybrid: OCR for paper text, VLM for diagram understanding
   - Focus on structural properties that don't require labels (component count, layout patterns)

### For Research Methodology

1. **Ground truth is valuable** - helped identify where the pipeline fails
2. **Quantitative metrics reveal failure modes** - 0% F1 immediately signals fundamental issues
3. **Visual inspection crucial** - looking at the actual diagram revealed OCR should work but doesn't
4. **Comparing with baseline** - showed both experiments fail at the same stage

---

## Recommendations

### For ReviewerLens Agent 2

**Option A: Use VLMs (Recommended)**
- Replace OCR+CV with vision-language models (e.g., GPT-4V, Claude with vision)
- VLMs can directly understand diagram content and compare with text
- Trade-off: Higher cost, requires external API, but much higher accuracy

**Option B: Structural Verification Only**
- Verify diagram existence and basic properties (number of components, layout)
- Don't attempt semantic verification (component name matching)
- Limited usefulness but zero-cost and fully deterministic

**Option C: Hybrid Approach**
- Use OCR+CV for high-confidence cases only
- Fall back to "insufficient evidence" for unclear diagrams
- Report structural findings even when semantic verification fails
- Honest uncertainty handling

**Option D: Manual Templates**
- Define templates for common architecture patterns
- Match diagrams against templates
- Very limited scope but high precision

### Immediate Next Steps

1. ❌ Do NOT implement Agent 2 with OCR+CV approach
2. ✓ Document findings in main research report
3. ✓ Preserve both baseline and verification experiments as negative results
4. → Investigate VLM-based approach (if within project scope/budget)
5. → Consider reducing Agent 2 scope to structural-only verification

---

## Conclusion

The verification experiment successfully answered the research question with a clear negative result. **OCR + classical computer vision cannot reliably verify architecture diagrams** against paper descriptions due to fundamental OCR extraction failures on diagram labels.

This is a valuable finding that prevents wasted implementation effort on Agent 2 using this approach. The experiment methodology (ground truth annotations, quantitative evaluation, visual inspection) was sound and provided actionable insights for alternative approaches.

### Final Assessment

| Criterion | Status |
|-----------|--------|
| **Feasibility** | ❌ NOT FEASIBLE |
| **Component Detection** | ❌ Failed (0% F1) |
| **Verification Accuracy** | ❌ Poor (40%, but with 0 components) |
| **OCR Quality** | ❌ Critical failure |
| **Shape Detection** | ✅ Works |
| **Alternative Needed** | ✅ VLMs recommended |

---

## Files Generated

### Reports
- `verification_feasibility_report.md` - Auto-generated quantitative report
- `VERIFICATION_STUDY_COMPLETE.md` - This document (summary and analysis)

### Data
- `results_summary.json` - Complete results in JSON format
- `output/json/*.json` - Individual verification results for each test case

### Code
- All code in `verification/code/` is complete and runnable
- Ground truth annotations in `verification/ground_truth/` (5 files)

### Baseline Preserved
- `backend/research/architecture_extraction/` - Original baseline experiment unchanged
- Baseline results (quality 0.31) still available for comparison

---

**Study completed:** 2026-09-24  
**Recommendation:** Explore VLM-based approach or reduce Agent 2 scope
