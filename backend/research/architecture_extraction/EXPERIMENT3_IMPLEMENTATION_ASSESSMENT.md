# Experiment 3: Hybrid OCR/CV + Text-LLM Verification
## Implementation Assessment

**Date:** 2026-09-24  
**Assessment Status:** Pre-implementation planning  
**Research Question:** Can OCR + classical CV extract sufficient structured evidence for a text-based LLM to perform meaningful architecture verification?

---

## 1. Understanding Previous Experiments

### Experiment 1: Baseline CV Extraction

**Goal:** Reconstruct complete architecture diagram graph

**Results:**
- Quality Score: 0.31/1.00
- Components Detected: 3.4 average (shape detection works)
- Connectors Detected: 0 (complete failure)
- OCR Success: Poor (1-3 labels per diagram)

**Key Finding:** Shape detection works, OCR and connector detection fail

### Experiment 2: OCR/CV Verification

**Goal:** Verify diagrams against paper text using only OCR+CV

**Results:**
- Component Detection F1: 0.0%
- Verification Accuracy: 40%
- Root Cause: OCR extracted only 1/3 labels on simple diagrams

**Key Finding:** Verification requires labeled components, but OCR fails to extract labels

### Critical Insight From Both Experiments

**The Same Failure Point:** OCR text extraction from diagram labels

- Experiment 1: Detected shapes but couldn't label them
- Experiment 2: Couldn't verify because no labeled components
- **Both fail at:** Tesseract cannot reliably extract text embedded in diagram components

---

## 2. What Changed: New Research Question

### Old Question (Experiments 1 & 2)
> "Can OCR + CV alone understand and verify architecture diagrams?"

**Answer:** NO - OCR fundamentally fails on diagram labels

### New Question (Experiment 3)
> "Can OCR + CV extract **sufficient structured evidence** for a text-LLM to perform meaningful verification?"

**Critical Difference:**
- Don't require perfect OCR
- Don't require complete extraction
- **Test whether partial/noisy evidence is still useful to an LLM**
- Separate visual extraction failures from reasoning failures

---

## 3. Architecture Separation

### Strict Constraint

```
┌─────────────────────────────────────────┐
│     Visual Extraction Layer             │
│  (OCR + Classical CV)                   │
│  - Tesseract                            │
│  - OpenCV                               │
│  - NO multimodal models                 │
│  - NO image understanding APIs          │
│                                         │
│  Output: Structured Evidence (JSON)     │
└─────────────────────────────────────────┘
                    │
                    ├── Text strings
                    ├── Bounding boxes
                    ├── Confidence scores
                    ├── Shape info
                    └── Connectivity evidence
                    │
                    ▼
┌─────────────────────────────────────────┐
│      Semantic Reasoning Layer           │
│  (Text-based LLM)                       │
│  - GPT-4, Claude, etc. (text API only)  │
│  - NO image input                       │
│  - NO vision capabilities               │
│                                         │
│  Output: Verification Report            │
└─────────────────────────────────────────┘
```

**Key Point:** LLM never sees the image, only structured evidence

---

## 4. Reusable Components From Previous Experiments

### From Baseline (Experiment 1)

| Component | Status | Reuse Strategy |
|-----------|--------|----------------|
| `ocr_extractor.py` | ✅ Working | Reuse but **enhance preprocessing** |
| `shape_detector.py` | ✅ Working | Reuse directly |
| `connector_detector.py` | ❌ Failed | Reuse but treat as low-confidence |
| `component_associator.py` | ⚠️ Partial | Reuse but keep unlabeled components |
| `models.py` | ✅ Working | Reuse data structures |

### From Verification (Experiment 2)

| Component | Status | Reuse Strategy |
|-----------|--------|----------------|
| `text_normalizer.py` | ✅ Working | Reuse for LLM input preprocessing |
| `paper_analyzer.py` | ⚠️ Over-captures | Simplify or let LLM handle |
| Ground truth files | ✅ Complete | Reuse all 5 test cases |
| Evaluation metrics | ✅ Working | Reuse evaluation logic |

---

## 5. Critical OCR Improvement Strategy

### Current State
- Tesseract extracts 1/3 labels on simple diagrams
- `min_confidence=30.0` (already very low)
- Whole-image OCR only

### Improvement Plan

#### A. Preprocessing Experiments (Must Test)

1. **Resolution scaling**
   - 2× upscaling
   - 3× upscaling
   - Compare OCR results

2. **Contrast/Threshold**
   - Grayscale conversion
   - Otsu thresholding
   - Adaptive thresholding
   - Histogram equalization
   - CLAHE (Contrast Limited Adaptive Histogram Equalization)

3. **Noise reduction**
   - Gaussian blur before threshold
   - Morphological operations (opening, closing)
   - Bilateral filtering

4. **Tesseract PSM modes**
   - Current: Default (PSM 3)
   - Try: PSM 6 (assume single uniform block)
   - Try: PSM 7 (treat as single text line)
   - Try: PSM 11 (sparse text, find as much as possible)

#### B. Region-Based OCR (New Approach)

**Key Insight:** Architecture diagram labels are inside bounded regions

**Strategy:**
1. Use ShapeDetector to find all bounded regions
2. Extract each region as separate sub-image
3. Apply preprocessing to each region
4. Run OCR on each region independently
5. Aggregate results

**Example:**
```text
Original diagram (900x650)
    ↓
Detect 3 shapes
    ↓
Extract 3 sub-images:
  - Shape 1: [100:170, 81:260]  → OCR → "React"
  - Shape 2: [120:220, 381:560] → OCR → "FastAPI"  
  - Shape 3: [145:245, 681:820] → OCR → "PostgreSQL"
```

**Benefit:** Focused OCR on relevant regions reduces noise

---

## 6. Proposed Experiment 3 Structure

```
backend/research/architecture_extraction/
│
├── baseline/                    [EXISTS - Experiment 1]
├── verification/                [EXISTS - Experiment 2]
│
└── hybrid_verification/         [NEW - Experiment 3]
    │
    ├── code/
    │   ├── models.py                    # Data structures
    │   ├── ocr_enhanced.py             # Enhanced OCR with preprocessing
    │   ├── region_ocr.py               # Region-based OCR
    │   ├── visual_extractor.py         # Complete visual extraction
    │   ├── evidence_builder.py         # Build structured JSON
    │   ├── llm_verifier.py             # LLM verification logic
    │   ├── hybrid_pipeline.py          # End-to-end pipeline
    │   └── run_hybrid_study.py         # Main experiment runner
    │
    ├── tests/
    │   └── test_ocr_preprocessing.py   # Test different OCR strategies
    │
    ├── ground_truth/                    # Reuse from Experiment 2
    │   └── [symlink or copy 5 files]
    │
    ├── output/
    │   ├── extracted/                   # Structured evidence JSON
    │   ├── annotated/                   # Debug visualizations
    │   ├── llm_results/                # LLM verification outputs
    │   └── comparisons/                # Ablation study results
    │
    ├── README.md
    ├── hybrid_verification_feasibility_report.md
    ├── results_summary.json
    └── HYBRID_STUDY_COMPLETE.md
```

---

## 7. Pipeline Implementation Plan

### Phase 1: Enhanced Visual Extraction

```python
# visual_extractor.py

class VisualExtractor:
    def __init__(self):
        self.ocr_enhanced = EnhancedOCR()     # Multiple preprocessing strategies
        self.region_ocr = RegionOCR()          # Region-based extraction
        self.shape_detector = ShapeDetector()  # Reuse from baseline
        self.connector_detector = ConnectorDetector()  # Reuse but low confidence
    
    def extract(self, image):
        # 1. Detect shapes
        shapes = self.shape_detector.detect_shapes(image)
        
        # 2. Try whole-image OCR with multiple preprocessing
        whole_image_ocr = self.ocr_enhanced.extract_with_preprocessing(image)
        
        # 3. Try region-based OCR
        region_ocr = self.region_ocr.extract_from_regions(image, shapes)
        
        # 4. Merge OCR results (prefer higher confidence)
        merged_ocr = self._merge_ocr(whole_image_ocr, region_ocr)
        
        # 5. Associate OCR with shapes
        components = self._associate(merged_ocr, shapes)
        
        # 6. Detect connectors (even if low confidence)
        connectors = self.connector_detector.detect_connectors(image, components)
        
        return components, connectors
```

### Phase 2: Evidence Building

```python
# evidence_builder.py

class EvidenceBuilder:
    def build_structured_evidence(self, components, connectors, paper_text):
        evidence = {
            "diagram": {
                "page": page_num
            },
            "components": [
                {
                    "id": comp.id,
                    "text": comp.label,  # May be None
                    "bbox": [x, y, w, h],
                    "ocr_confidence": conf,
                    "visual_confidence": shape_conf
                }
                for comp in components
            ],
            "connections": [
                {
                    "source": conn.source_id,
                    "target": conn.target_id,
                    "direction": "forward|backward|unknown",
                    "confidence": conn.confidence
                }
                for conn in connectors
            ],
            "extraction_metadata": {
                "total_shapes": len(shapes),
                "labeled_components": len([c for c in components if c.label]),
                "unlabeled_components": len([c for c in components if not c.label]),
                "ocr_method": "enhanced_preprocessing + region_based"
            }
        }
        
        return evidence
```

### Phase 3: LLM Verification

```python
# llm_verifier.py

class LLMVerifier:
    def __init__(self, llm_client):
        self.llm = llm_client  # Text-based API only
    
    def verify(self, paper_text, diagram_evidence):
        prompt = self._build_prompt(paper_text, diagram_evidence)
        
        response = self.llm.complete(
            prompt=prompt,
            response_format="json"
        )
        
        verification = json.loads(response)
        
        return verification
    
    def _build_prompt(self, paper_text, evidence):
        return f"""
You are verifying whether an architecture diagram is consistent
with the architecture described in a research paper.

IMPORTANT: The diagram evidence was extracted using OCR and
classical computer vision. It may be:
- Incomplete (some components not detected)
- Uncertain (low confidence scores)
- Noisy (OCR errors)

Do NOT assume undetected elements are absent.
Only use the evidence provided.

PAPER DESCRIPTION:
{paper_text}

EXTRACTED DIAGRAM EVIDENCE:
{json.dumps(evidence, indent=2)}

Task:
1. Match diagram components with paper components
2. Identify potential inconsistencies
3. Clearly distinguish:
   - Verified consistency
   - Potential inconsistency (with evidence)
   - Insufficient evidence

Return JSON with this structure:
{{
  "component_analysis": {{
    "matched": [list of matched component pairs],
    "potentially_missing": [components in paper, not in diagram],
    "potentially_extra": [components in diagram, not in paper],
    "uncertain": [components with insufficient evidence]
  }},
  "relationship_analysis": {{...}},
  "evidence_quality": {{
    "component_evidence": 0.0-1.0,
    "relationship_evidence": 0.0-1.0,
    "overall": 0.0-1.0
  }},
  "verification": {{
    "status": "CONSISTENT|POTENTIAL_INCONSISTENCY|INSUFFICIENT_EVIDENCE",
    "reasoning": [list of evidence-based explanations]
  }}
}}
"""
```

---

## 8. Evaluation Strategy

### Stage A: Extraction Quality (Visual Layer)

Measure for each diagram:

1. **OCR Metrics**
   - Text detection precision/recall
   - Character-level accuracy
   - Improvement over baseline

2. **Component Metrics**
   - Labeled components detected
   - Unlabeled shapes detected
   - Component-to-shape association rate

3. **Connectivity Metrics**
   - Connectors detected
   - Source/target associations
   - Direction accuracy

### Stage B: Verification Quality (LLM Layer)

Measure against ground truth:

1. **Component Matching**
   - True positives (correct matches)
   - False positives (incorrect extra components)
   - False negatives (missed components)
   - Precision, Recall, F1

2. **Verification Accuracy**
   - Correct verification status (CONSISTENT vs POTENTIAL_INCONSISTENCY)
   - Appropriate use of INSUFFICIENT_EVIDENCE
   - Quality of reasoning

3. **Uncertainty Handling**
   - Does LLM correctly identify uncertain evidence?
   - Does it avoid false inconsistencies due to OCR failure?

### Stage C: Ablation Study

Compare 5 configurations:

| Configuration | Paper Text | Components | Positions | Connections | Confidence |
|---------------|------------|------------|-----------|-------------|------------|
| A: Paper only | ✓ | ✗ | ✗ | ✗ | ✗ |
| B: + Components | ✓ | ✓ | ✗ | ✗ | ✗ |
| C: + Positions | ✓ | ✓ | ✓ | ✗ | ✗ |
| D: + Connections | ✓ | ✓ | ✓ | ✓ | ✗ |
| E: Full evidence | ✓ | ✓ | ✓ | ✓ | ✓ |

**Research Question:** Which evidence contributes most to verification accuracy?

---

## 9. Success Criteria

### Minimum Success Threshold

The approach is considered **promising** if:

```
(Extraction improves over baseline)
AND
(LLM verification with evidence > LLM verification with paper only)
```

Specific metrics:

- OCR text detection: >50% (baseline was ~33%)
- Labeled components: ≥2 per diagram (baseline was 0-3)
- Verification accuracy: ≥60% (vs baseline 40%)
- Improvement over paper-only: ≥15 percentage points

### Ideal Success

- OCR text detection: ≥70%
- Labeled components: ≥4 per diagram
- Verification accuracy: ≥80%
- Evidence quality scores: ≥0.6

---

## 10. Implementation Timeline

### Step 1: OCR Enhancement (Day 1)

- [x] Assessment complete
- [ ] Implement enhanced OCR with preprocessing
- [ ] Implement region-based OCR
- [ ] Test on 01_simple_3component diagram
- [ ] Measure improvement

### Step 2: Visual Extraction (Day 1-2)

- [ ] Integrate enhanced OCR with shape detector
- [ ] Build evidence extraction pipeline
- [ ] Generate structured JSON for all 5 test diagrams
- [ ] Create debug visualizations

### Step 3: LLM Integration (Day 2)

- [ ] Implement LLM verifier
- [ ] Create verification prompts
- [ ] Test on 1-2 diagrams
- [ ] Refine prompt based on results

### Step 4: Full Evaluation (Day 2-3)

- [ ] Run complete pipeline on all 5 diagrams
- [ ] Calculate extraction metrics
- [ ] Calculate verification metrics
- [ ] Run ablation study

### Step 5: Analysis & Report (Day 3)

- [ ] Error analysis (extraction vs reasoning failures)
- [ ] Generate feasibility report
- [ ] Create HYBRID_STUDY_COMPLETE.md
- [ ] Document recommendations

---

## 11. Risk Assessment

### High Risk Issues

1. **OCR still fails even with preprocessing**
   - Mitigation: Focus on partial evidence approach
   - Fallback: Test with manually entered labels

2. **LLM invents inconsistencies from incomplete evidence**
   - Mitigation: Emphasize uncertainty handling in prompt
   - Fallback: Adjust prompt engineering

3. **No measurable improvement over paper-only baseline**
   - Mitigation: Analyze where evidence helps vs hurts
   - Decision point: If evidence doesn't help, stop experiment

### Medium Risk Issues

1. **Region-based OCR slower than expected**
   - Mitigation: Optimize region extraction
   - Acceptable: Performance not critical for research

2. **Connector detection still yields 0 connections**
   - Mitigation: Use spatial proximity as weak signal
   - Acceptable: Test verification without connections

---

## 12. Decision Points

### After OCR Enhancement Testing

**If OCR improvement < 20%:**
- Continue with current results
- Test whether partial labels still help LLM
- Document limitations clearly

### After Initial LLM Testing

**If LLM verification = paper-only performance:**
- Analyze why evidence doesn't help
- Adjust prompt to better use evidence
- Consider stopping if no path forward

### After Full Evaluation

**If verification accuracy < 50%:**
- Classify as NOT FEASIBLE
- Document why hybrid approach failed
- Recommend VLM-based approach

**If verification accuracy 50-70%:**
- Classify as PARTIALLY FEASIBLE
- Identify which diagrams work vs fail
- Recommend hybrid with fallback

**If verification accuracy > 70%:**
- Classify as FEASIBLE
- Design production architecture
- Recommend for Agent 2 implementation

---

## 13. Key Differences from Previous Experiments

| Aspect | Experiment 1 | Experiment 2 | Experiment 3 |
|--------|--------------|--------------|--------------|
| **Goal** | Reconstruct diagram | Verify with CV only | Verify with CV→LLM |
| **OCR Strategy** | Whole-image, basic | Whole-image, basic | Enhanced + region-based |
| **Unlabeled Components** | Reported | Filtered out | Kept with low confidence |
| **Connectors** | Required perfect | Used spatial proxy | Treated as uncertain evidence |
| **Verification** | N/A | Rule-based matching | LLM semantic reasoning |
| **Success Metric** | Complete extraction | Perfect verification | Useful partial evidence |

---

## 14. Novelty of This Approach

This experiment tests a novel hypothesis:

> **Local, deterministic visual evidence extraction combined with LLM semantic reasoning may achieve acceptable verification accuracy without requiring expensive multimodal models.**

**Benefits if successful:**
- No external vision API costs
- Deterministic evidence extraction
- Explainable visual evidence
- Lower latency
- Privacy-preserving (no images sent to external services)

**Trade-offs:**
- More complex pipeline
- Potential accuracy ceiling due to OCR limitations
- Requires careful uncertainty handling

---

## 15. Final Assessment Summary

### Reusable Components
✅ Shape detection (works)  
✅ Ground truth (5 diagrams ready)  
✅ Evaluation metrics (ready)  
⚠️ OCR extraction (needs enhancement)  
⚠️ Connector detection (use but low confidence)  

### New Components Needed
- Enhanced OCR with preprocessing
- Region-based OCR
- Evidence builder (JSON structure)
- LLM verifier (prompt + API)
- Ablation study runner

### Estimated Effort
- OCR enhancement: 4-6 hours
- Pipeline integration: 2-3 hours
- LLM integration: 2-3 hours
- Evaluation: 2-3 hours
- Report generation: 2-3 hours
- **Total: ~12-18 hours** (1.5-2 days)

### Go/No-Go Decision
✅ **GO** - Proceed with Experiment 3

**Reasoning:**
1. Clear research question with measurable outcomes
2. Reusable components reduce implementation time
3. Novel approach worth testing
4. Clear decision criteria for success/failure
5. Low risk - can stop if early results are negative

---

## 16. Next Steps

1. ✅ **Assessment complete** (this document)
2. → **Create experiment directory structure**
3. → **Implement enhanced OCR with preprocessing tests**
4. → **Implement region-based OCR**
5. → **Test OCR improvements on simple diagram**
6. → **If OCR improved: continue with full pipeline**
7. → **If OCR still fails: document and decide next steps**

---

**Assessment Status:** ✅ COMPLETE  
**Decision:** GO for Experiment 3 implementation  
**Next:** Create hybrid_verification directory and start OCR enhancement
