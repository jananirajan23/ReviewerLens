# LLM Error Handling and Status Labeling

## Problem Statement

**User Requirement**:
> "LLM failures should not appear as architecture findings. A 413 token limit error is not an inconsistency - it's a technical failure. Handle LLM errors separately so architecture verification results aren't misrepresented."

**Previous Behavior**:
- LLM errors appeared under "Uncertain Findings"
- Status showed "INSUFFICIENT EVIDENCE" for LLM failures
- No distinction between "couldn't verify" vs "LLM crashed"
- Users couldn't tell if the diagram was actually problematic or just hit a technical error

## Solution Implemented

### 1. New Status: `LLM_ERROR`

**Added 4th verification status**:
```python
class VerificationStatus(str, Enum):
    CONSISTENT = "consistent"                    # Diagram matches paper
    INCONSISTENT = "inconsistent"                # Meaningful architectural conflicts
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"  # Can't verify (low quality evidence)
    LLM_ERROR = "llm_error"                     # Technical failure (NOT an architecture finding)
```

**Key distinction**:
- `INSUFFICIENT_EVIDENCE` = Evidence quality too low to verify architecture
- `LLM_ERROR` = LLM/API failed (token limit, timeout, etc.)

### 2. Status Labels & Reasoning

**Added clear human-readable labels**:
```python
class VerificationResult(BaseModel):
    status: VerificationStatus  # enum value
    status_label: str          # "CONSISTENT" | "INCONSISTENT" | "INSUFFICIENT EVIDENCE" | "LLM ERROR"
    status_reasoning: str      # Clear explanation of why this status was assigned
    # ... other fields
    llm_error: Optional[str]   # LLM/API error message (separate from architecture findings)
```

**Example outputs**:

**Success case**:
```json
{
  "status": "consistent",
  "status_label": "CONSISTENT",
  "status_reasoning": "The extracted diagram components match the paper's Transformer architecture description. Core components (encoder, decoder, attention mechanisms) are present and correctly labeled.",
  "confidence": 0.85,
  "llm_error": null
}
```

**LLM failure case**:
```json
{
  "status": "llm_error",
  "status_label": "LLM ERROR",
  "status_reasoning": "Verification could not be completed due to an LLM/API technical error. This is NOT an architecture finding.",
  "confidence": 0.0,
  "uncertain_findings": [],  // Empty - not an architecture issue
  "llm_error": "LLM API call failed: Error code: 413 - Request too large for model. Limit 8000, Requested 8333"
}
```

### 3. Tolerant Inconsistency Detection

**Updated system prompt** to avoid flagging minor issues:

```python
"""
IMPORTANT: Only flag MEANINGFUL architectural inconsistencies. Minor differences, spelling variations, 
or slight naming differences should NOT be considered inconsistencies. Focus on:
- Significant missing components that are central to the architecture
- Components that fundamentally contradict the paper's description
- Major relationship mismatches

Do NOT flag as inconsistent:
- Minor spelling variations (e.g., "Auth Service" vs "Authentication Service")
- OCR errors that don't change semantic meaning
- Missing minor/optional components
- Slight naming differences
"""
```

**Why this matters**:
- OCR produces variations: "FastAPl" (OCR error) should match "FastAPI"
- Diagrams use abbreviations: "Auth Svc" vs "Authentication Service"
- Minor differences ≠ architectural problems

### 4. Frontend Display

**Status Badge**:
```tsx
<StatusBadge 
  label={verification.status_label}  // "CONSISTENT" not "consistent"
  variant={getStatusVariant(verification.status)}
/>
```

**LLM Error Alert** (only shown if `llm_error` present):
```tsx
{verification.llm_error && (
  <div className={styles.llmErrorAlert}>
    <h4>⚠️ Technical Error</h4>
    <p>
      Verification could not be completed due to an LLM/API error. 
      This is not an architecture finding.
    </p>
    <details>
      <summary>Error Details</summary>
      <pre>{verification.llm_error}</pre>
    </details>
  </div>
)}
```

**Status Section** (prominently displayed):
```tsx
<div className={styles.statusSection}>
  <h4>{verification.status_label}</h4>
  <p>{verification.status_reasoning}</p>
</div>
```

## Error Handling Flow

### Backend

```python
# architecture_verification.py

def verify(evidence, paper_text):
    try:
        response = llm.chat_json(system_prompt, user_prompt)
        return parse_llm_response(response)
    except LLMClientError as exc:
        logger.error(f"LLM verification failed: {exc}")
        return _llm_error(str(exc))  # Returns status=LLM_ERROR

def _llm_error(error_msg: str) -> VerificationResult:
    return VerificationResult(
        status=VerificationStatus.LLM_ERROR,
        status_label="LLM ERROR",
        status_reasoning="Verification could not be completed due to an LLM/API technical error.",
        confidence=0.0,
        uncertain_findings=[],  # NOT an architecture finding
        llm_error=error_msg     # Stored separately
    )
```

### Frontend

```tsx
// DiagramCard.tsx

// 1. Show LLM error alert if present
{verification.llm_error && <LLMErrorAlert error={verification.llm_error} />}

// 2. Display clear status label
<StatusBadge label={verification.status_label} />

// 3. Show status reasoning
<p>{verification.status_reasoning}</p>

// 4. Uncertain findings only for architecture issues
{verification.uncertain_findings.length > 0 && (
  <div>Architecture findings that couldn't be verified...</div>
)}
```

## Status Label Definitions

| Status | Label | Meaning | Confidence | Display |
|--------|-------|---------|------------|---------|
| `consistent` | CONSISTENT | Diagram matches paper description, no meaningful conflicts | 0.6-1.0 | Green badge |
| `inconsistent` | INCONSISTENT | Significant architectural contradictions detected | 0.3-1.0 | Red/warning badge |
| `insufficient_evidence` | INSUFFICIENT EVIDENCE | Evidence quality too low to verify (OCR failed, no components detected) | 0.0-0.4 | Gray badge |
| `llm_error` | LLM ERROR | Technical failure (token limit, API error, timeout) | 0.0 | Yellow/warning badge + alert box |

## Example Scenarios

### Scenario 1: Successful Verification
```
Status: CONSISTENT
Label: CONSISTENT
Reasoning: "The Transformer architecture diagram correctly shows the encoder-decoder structure with multi-head attention layers as described in the paper."
Confidence: 85%
LLM Error: None
```

### Scenario 2: Minor Naming Variation (Should NOT be flagged)
```
Diagram: "Auth Service"
Paper: "Authentication Service"

Status: CONSISTENT (not inconsistent!)
Reasoning: "Component labels match semantically despite minor naming variations."
```

### Scenario 3: Meaningful Inconsistency
```
Diagram shows: "Monolithic Architecture"
Paper describes: "Microservices Architecture"

Status: INCONSISTENT
Reasoning: "The diagram depicts a monolithic structure, contradicting the paper's microservices approach."
```

### Scenario 4: Poor OCR Quality
```
Extracted: 3 unlabeled boxes, no text detected
Evidence quality: 0.15

Status: INSUFFICIENT EVIDENCE
Reasoning: "OCR extraction quality too low to identify components. Cannot confidently verify architecture."
LLM Error: None
```

### Scenario 5: Token Limit Exceeded
```
Evidence: 118 components (after deduplication: 30)
Paper text: 5000 chars
Total tokens: 8333 (exceeds 8000 limit)

Status: LLM ERROR
Label: LLM ERROR
Reasoning: "Verification could not be completed due to an LLM/API technical error. This is NOT an architecture finding."
Confidence: 0%
LLM Error: "Error 413 - Request too large for model. Limit 8000, Requested 8333"
```

## Benefits

### For Users

**Before**:
```
Overall Status: Insufficient Evidence
Uncertain Findings:
  - LLM verification failed: Error 413 - Token limit exceeded
```
❌ User thinks: "Is my diagram bad or is this a system error?"

**After**:
```
Overall Status: LLM ERROR

⚠️ Technical Error
Verification could not be completed due to an LLM/API error. 
This is not an architecture finding.

[Error Details]
Error 413 - Request too large for model. Limit 8000, Requested 8333
```
✅ User thinks: "System issue, not my diagram. Try again or contact support."

### For Developers

- **Clear separation**: Architecture findings vs technical failures
- **Debugging**: `llm_error` field contains full error for logs
- **Monitoring**: Can track LLM_ERROR rate separately from verification quality
- **Graceful degradation**: System continues even if one diagram fails

## Testing

### Unit Tests (Backend)

```python
def test_llm_error_status():
    verifier = ArchitectureVerifier(llm_client)
    
    # Simulate LLM failure
    with patch('llm_client.chat_json', side_effect=LLMClientError("Token limit")):
        result = verifier.verify(evidence, paper_text)
    
    assert result.status == VerificationStatus.LLM_ERROR
    assert result.status_label == "LLM ERROR"
    assert result.confidence == 0.0
    assert result.uncertain_findings == []  # Not an architecture finding
    assert result.llm_error is not None
    assert "Token limit" in result.llm_error
```

### Integration Tests

Upload "Attention Is All You Need" PDF:
- ✅ Page 3 diagram (118 components) → After deduplication, verifies successfully
- ✅ LLM errors displayed separately in yellow alert box
- ✅ Status badges use clear labels (CONSISTENT, not "consistent")

## Related Files

**Backend**:
- `backend/app/schemas/architecture.py` - Added `LLM_ERROR` status, `status_label`, `status_reasoning`, `llm_error` fields
- `backend/app/services/architecture_verification.py` - Implemented `_llm_error()`, updated system prompt

**Frontend**:
- `frontend/src/modules/architecture/types/index.ts` - Updated `VerificationStatus` and `VerificationResult` types
- `frontend/src/modules/architecture/components/DiagramCard.tsx` - LLM error alert, status label display
- `frontend/src/modules/architecture/components/DiagramCard.module.css` - Styling for error alerts

## Configuration

No configuration changes needed. The system automatically:
1. Detects LLM failures (exception handling)
2. Returns `LLM_ERROR` status
3. Frontend displays error alert

## Status

✅ **IMPLEMENTED** - Graceful LLM error handling active
- Status labels: CONSISTENT | INCONSISTENT | INSUFFICIENT EVIDENCE | LLM ERROR
- LLM errors separated from architecture findings
- Frontend displays clear error alerts
- Tolerant inconsistency detection (only meaningful issues flagged)

---

**Date Implemented**: 2026-09-24  
**Agent 2 Version**: 0.4.0  
**Related Issues**: Token limit handling, Evidence deduplication
