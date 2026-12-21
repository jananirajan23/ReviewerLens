# Hybrid Verification Feasibility Study - Results
**Generated:** 2026-09-24 16:49:25
**Test Cases:** 5
**Approach:** OCR/CV Extraction → Structured Evidence → Text-LLM Verification

---
## Executive Summary
- **Test Cases:** 5/5 successful
- **Extraction F1:** 0.0%
- **Evidence Quality:** 66.6%
- **Verification Accuracy:** 0/5 (0%)

**vs Baseline (Experiment 2):**
- Component F1: 0.0% vs 0.0% (baseline)
- Verification: 0% vs 40% (baseline)


---
## Extraction Performance
| Metric | Average | Range |
|--------|---------|-------|
| Component F1 | 0.0% | 0.0% - 0.0% |
| OCR Quality | 67.1% | 48.5% - 87.5% |
| Labeled Components | 8.2 | 2 - 17 |
| Connections | 1.4 | 0 - 4 |


---
## Verification Performance
**Verification Accuracy:** 0/5 (0%)

**Status Distribution:**
- POTENTIAL_INCONSISTENCY: 2 (40%)
- INSUFFICIENT_EVIDENCE: 3 (60%)


---
## Detailed Test Results

### 1. 01_simple_3component_gt
**Diagram:** 01_simple_3component.png

**Extraction:**
- Components: 3/3
- F1: 0.0%
- Connections: 0

**Verification:** ✗ POTENTIAL_INCONSISTENCY (expected: CONSISTENT)


### 2. 02_three_layer_gt
**Diagram:** 02_three_layer.png

**Extraction:**
- Components: 15/15
- F1: 0.0%
- Connections: 1

**Verification:** ✗ POTENTIAL_INCONSISTENCY (expected: CONSISTENT)


### 3. 03_complex_multiconnected_gt
**Diagram:** 03_complex_multiconnected.png

**Extraction:**
- Components: 17/23
- F1: 0.0%
- Connections: 2

**Verification:** ✗ INSUFFICIENT_EVIDENCE (expected: POTENTIAL_INCONSISTENCY)


### 4. 06_many_to_one_gt
**Diagram:** 06_many_to_one.png

**Extraction:**
- Components: 4/7
- F1: 0.0%
- Connections: 4

**Verification:** ✗ INSUFFICIENT_EVIDENCE (expected: POTENTIAL_INCONSISTENCY)


### 5. 09_poor_quality_gt
**Diagram:** 09_poor_quality.png

**Extraction:**
- Components: 2/2
- F1: 0.0%
- Connections: 0

**Verification:** ✗ INSUFFICIENT_EVIDENCE (expected: CONSISTENT)


---
## Feasibility Conclusion
### Conclusion: LIMITED FEASIBILITY

While enhanced OCR improved extraction, overall verification accuracy remains insufficient for production use.

