# Partial Diagram Handling - Avoiding False Positives

## Problem Statement

**User Observation**: "These components are flagged as 'Potentially Missing' but they're actually NOT in the diagram itself!"

**Example**:
```
Potentially Missing Components (3):
- Encoder stack (repeated N layers)
- Decoder stack (repeated N layers)  
- Encoder-Decoder (cross) Attention
```

**Reality**: This is a **detail diagram** showing only the attention mechanism, not the full Transformer architecture.

## Root Cause

The LLM was analyzing verification as:
1. Read paper: "Transformer has encoder, decoder, attention"
2. Read diagram: "Attention, Q, K, V detected"
3. Conclude: "Encoder and decoder are MISSING" ❌

**This is incorrect** because:
- Papers have MULTIPLE diagrams
- Each diagram shows a DIFFERENT aspect/detail
- A detail diagram of attention is not "missing" encoder/decoder
- It's intentionally focused on ONE part

## Solution Implemented

### 1. Updated System Prompt

Added explicit guidance about partial diagrams:

```
CRITICAL: About "Potentially Missing" Components
- A paper may have MULTIPLE diagrams, each showing different aspects
- This diagram may intentionally focus on ONE part of the architecture
- Do NOT flag components as "missing" just because they're mentioned in the paper
- ONLY flag as "potentially missing" if:
  * The diagram's CAPTION suggests it should show this component
  * The surrounding TEXT explicitly claims this component is in THIS diagram
  * The component is central to what THIS diagram represents
```

### 2. Added Diagram Caption Context

Now the LLM receives:

```
# Diagram Context

**Diagram Caption**: "Multi-Head Attention Mechanism (Detail)"

This specific diagram may be a detail view, partial view, or one of multiple diagrams in the paper.
Consider what THIS diagram appears to focus on based on its extracted components and caption.
```

**Why this helps**:
- Caption "Multi-Head Attention Mechanism (Detail)" → LLM knows it's a detail view
- Caption "Complete Transformer Architecture" → LLM knows to expect full architecture
- No caption → LLM assumes partial view (conservative)

### 3. Examples in Prompt

Added concrete examples to guide the LLM:

**Example (GOOD)**:
```
Paper mentions: "Encoder and Decoder"
Diagram caption: "Multi-Head Attention Mechanism Detail"
Extracted: "Attention", "Q", "K", "V"
Result: CONSISTENT ✅ (detail view, encoder/decoder not expected)
```

**Example (BAD - Don't do this)**:
```
Paper mentions: "Encoder and Decoder"
Diagram extracted: "Attention", "Q", "K", "V"
Result: Missing encoder/decoder ❌ WRONG!
```

## Implementation Details

### Code Changes

**`architecture_verification.py`**:

```python
def verify(
    self,
    evidence: StructuredEvidence,
    paper_text: str,
    diagram_caption: Optional[str] = None  # NEW parameter
) -> VerificationResult:
    # ... 
    prompt = self._build_verification_prompt(
        evidence, 
        paper_text_truncated, 
        diagram_caption  # Pass caption
    )
```

**`agent2.py`** (API):

```python
verification = verifier.verify(
    evidence, 
    paper_text,
    diagram_caption=candidate.caption  # Pass caption from detection
)
```

### Caption Detection

Captions are already detected during diagram detection:

```python
# diagram_detection.py
candidate = DiagramCandidate(
    diagram_id=f"page{page}_img{idx}",
    page=page,
    confidence=confidence,
    caption=caption,  # Extracted from PDF figure captions
    ...
)
```

## Behavior Changes

### Before Fix

**Attention Diagram** (detail view):
```
Status: CONSISTENT
Potentially Missing (3):
  - Encoder stack  ❌ False positive
  - Decoder stack  ❌ False positive
  - Cross Attention ❌ False positive
```

**User confusion**: "Are these missing or not??"

### After Fix

**Attention Diagram** (detail view with caption):
```
Status: CONSISTENT
Status Reasoning: "This diagram focuses on the multi-head attention 
mechanism detail. The extracted components (Q, K, V, Attention) match 
the diagram's apparent scope. Encoder/decoder stacks are not expected 
in this detail view."

Potentially Missing: (empty) ✅
```

**Clear understanding**: This is a focused detail diagram.

## Decision Logic

The LLM now follows this decision tree:

```
┌─────────────────────────────┐
│ Check Diagram Caption       │
└─────────────────────────────┘
           ↓
     ┌─────────┴─────────┐
     │                   │
  Contains             No mention
  "Detail"             of scope
  "Mechanism"          │
  "Close-up"           │
     │                 ↓
     ↓           Assume partial
 Detail view      (conservative)
     │                 │
     └────────┬────────┘
              ↓
  ┌────────────────────────────┐
  │ What components extracted? │
  └────────────────────────────┘
              ↓
        Match against
        DIAGRAM SCOPE
        (not full paper)
              ↓
  ┌────────────────────────────┐
  │ Consistent with scope?     │
  └────────────────────────────┘
     │              │
   Yes             No
     │              │
     ↓              ↓
 CONSISTENT   INCONSISTENT/
              INSUFFICIENT
```

## Examples

### Example 1: Attention Detail

**Caption**: "Multi-Head Attention Mechanism"

**Paper text**: "The Transformer uses stacked encoder and decoder layers..."

**Extracted**: Q, K, V, Attention, Linear, Softmax

**Result**: ✅ CONSISTENT
- **Reasoning**: "Detail view of attention. Components match mechanism description."
- **Potentially Missing**: (empty)

### Example 2: Full Architecture

**Caption**: "Complete Transformer Architecture"

**Paper text**: "The Transformer has encoder, decoder, and attention..."

**Extracted**: Attention, Q, K, V (missing encoder/decoder)

**Result**: ⚠️ INSUFFICIENT_EVIDENCE
- **Reasoning**: "Caption suggests full architecture but only attention components detected. May be OCR limitation."
- **Potentially Missing**: Encoder, Decoder (valid in this case)

### Example 3: No Caption

**Caption**: None

**Paper text**: "The system has frontend, backend, and database..."

**Extracted**: API Gateway, Auth Service

**Result**: ✅ CONSISTENT
- **Reasoning**: "Partial view assumed (no caption). Extracted components are valid system parts."
- **Potentially Missing**: (empty - conservative)

## Testing

### Unit Tests

**`test_adaptive_token_reduction.py`** - Added 2 new tests:

1. `test_detail_diagram_not_flagged_as_missing`: Detail diagram should NOT flag encoder/decoder
2. `test_full_diagram_can_flag_missing`: Full diagram CAN flag missing components

```bash
cd backend
python -m pytest tests/test_adaptive_token_reduction.py::TestPartialDiagramVerification -v
# Result: 2 passed in 0.06s ✅
```

### Integration Test

Upload "Attention Is All You Need" PDF:
- **Diagram 1** (Page 3): "The Transformer model architecture"
  - Shows: Full structure
  - Expected: Can flag missing if incomplete
  
- **Diagram 2** (Page 5): "Multi-head attention"
  - Shows: Attention detail
  - Expected: Should NOT flag encoder/decoder as missing ✅

## False Positive Prevention

### What We Prevent

❌ **Before**: Any component in paper not in diagram → "Potentially Missing"
✅ **After**: Only components expected IN THIS DIAGRAM → "Potentially Missing"

### Conservative Approach

When in doubt, assume partial view:
- No caption → Assume partial ✅
- Vague caption → Assume partial ✅
- Only explicit "Complete" / "Full" → Expect everything

**Why**: Better to under-report missing components than false positives

## User Experience

### Before

User: "Why does it say encoder/decoder are missing? I'm looking at the attention diagram!"

**Confusion**: Can't tell if diagram is wrong or verification is wrong.

### After

User sees:
```
✅ CONSISTENT

Status Reasoning:
"This diagram shows the multi-head attention mechanism in detail.
The extracted components (Q, K, V, Scaled Dot-Product Attention)
match the attention mechanism description in the paper."

Matched Components: 5
Potentially Missing: 0
```

**Clarity**: Diagram verified against its actual scope.

## Configuration

No configuration needed - behavior is automatic based on:
1. Diagram caption (if available)
2. Component evidence
3. LLM reasoning

## Limitations

### When It Still Might Flag False Positives

1. **Misleading Caption**:
   - Caption says "Complete Architecture"
   - But diagram only shows partial
   - LLM will flag missing (correct based on caption)

2. **Very Poor OCR**:
   - Full diagram intended
   - But only 2 components extracted
   - May flag as INSUFFICIENT_EVIDENCE (appropriate)

3. **Multi-Part Diagrams**:
   - Single diagram split across pages
   - Each page analyzed separately
   - May flag each part as incomplete

### These Are Acceptable

These scenarios represent:
- Genuine ambiguity (misleading caption)
- Technical limitation (poor OCR)
- Multi-page complexity

In all cases, user gets INSUFFICIENT_EVIDENCE, not false INCONSISTENT.

## Related Files

**Backend**:
- `app/services/architecture_verification.py` - Caption handling, updated prompt
- `app/api/agent2.py` - Pass caption to verifier
- `tests/test_adaptive_token_reduction.py` - Tests for partial diagram handling

**Documentation**:
- `docs/LLM_ERROR_HANDLING.md` - Overall error handling
- `docs/ADAPTIVE_TOKEN_REDUCTION.md` - Token management
- `docs/PARTIAL_DIAGRAM_HANDLING.md` - This document

## Status

✅ **IMPLEMENTED & TESTED** - Partial diagram handling active
- Caption context passed to LLM
- Conservative "potentially missing" detection
- 2 new tests passing (12 total in adaptive suite)
- False positives significantly reduced

---

**Date Implemented**: 2026-09-24  
**Agent 2 Version**: 0.4.0  
**Issue**: False "potentially missing" for detail diagrams
**Solution**: Caption-aware verification with conservative assumptions
