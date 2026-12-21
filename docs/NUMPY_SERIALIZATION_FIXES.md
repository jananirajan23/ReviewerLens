# NumPy Serialization Fixes for Agent 2

## Problem Summary

Agent 2 was failing with `TypeError: cannot unpack non-iterable numpy.int32 object` errors during diagram analysis. This occurred because:

1. **OpenCV and NumPy return native NumPy types** (numpy.int32, numpy.int64, numpy.float32, etc.)
2. **FastAPI/Pydantic JSON serialization cannot handle NumPy types** - only Python native types (int, float, list, dict)
3. **Multiple locations in the code** passed NumPy types directly to Pydantic models

## Root Causes

### 1. OCR Bounding Boxes (numpy.int32)
**Location**: `architecture_extraction.py` line 169-172

OCR results from Tesseract via pytesseract return bounding boxes as NumPy arrays with int32 elements:
```python
ocr.bbox = numpy.array([x, y, w, h])  # Elements are numpy.int32
```

**Original buggy code:**
```python
x, y, w, h = ocr.bbox
bbox = (x, y, x + w, y + h)  # Still numpy.int32!
center = (cx, cy)  # arithmetic on numpy types
```

### 2. OpenCV HoughLinesP (numpy.int32)
**Location**: `architecture_extraction.py` line 365

OpenCV's `cv2.HoughLinesP()` returns lines as `numpy.ndarray` with shape `(N, 1, 4)`:
```python
lines = cv2.HoughLinesP(...)  # Returns numpy.ndarray([[x1,y1,x2,y2], ...])
```

**Original buggy code:**
```python
for line in lines:
    x1, y1, x2, y2 = line[0]  # Unpacks to numpy.int32, not int
```

### 3. Evidence Builder (incomplete conversion)
**Location**: `architecture_evidence.py` line 72-73

**Original buggy code:**
```python
bbox=list(comp.bbox),  # list([numpy.int32, ...]) still contains numpy types!
center=list(comp.center),  # list([numpy.float32, ...]) still contains numpy types!
```

The `list()` constructor creates a list **but does not convert element types**.

## Fixes Applied

### Fix 1: Component Creation (architecture_extraction.py)
**Line 169-172**

```python
# BEFORE (buggy)
x, y, w, h = ocr.bbox
bbox = (x, y, x + w, y + h)
cx = x + w / 2
cy = y + h / 2
center = (cx, cy)

# AFTER (fixed)
x, y, w, h = ocr.bbox
bbox = (int(x), int(y), int(x + w), int(y + h))  # Explicit int() conversion
cx = float(x + w / 2)  # Explicit float() conversion
cy = float(y + h / 2)
center = (cx, cy)
```

**Why this works**: `int()` and `float()` convert NumPy scalar types to Python native types.

### Fix 2: Line Detection (architecture_extraction.py)
**Line 362-368**

```python
# BEFORE (buggy)
for line in lines:
    x1, y1, x2, y2 = line[0]  # Fails if line[0] is numpy.int32

# AFTER (fixed)
for line in lines:
    # Handle different OpenCV HoughLinesP return formats
    if isinstance(line[0], (list, np.ndarray)):
        x1, y1, x2, y2 = int(line[0][0]), int(line[0][1]), int(line[0][2]), int(line[0][3])
    else:
        x1, y1, x2, y2 = int(line[0]), int(line[1]), int(line[2]), int(line[3])
```

**Why this works**: 
- Handles both `[[x1,y1,x2,y2]]` and `[x1,y1,x2,y2]` formats
- Explicit `int()` conversion on each element

### Fix 3: Evidence Builder (architecture_evidence.py)
**Line 70-72**

```python
# BEFORE (buggy)
bbox=list(comp.bbox),  # Shallow copy, elements still numpy types
center=list(comp.center),

# AFTER (fixed)
bbox=[int(x) for x in comp.bbox],  # List comprehension with int() conversion
center=[float(x) for x in comp.center],  # List comprehension with float() conversion
```

**Why this works**: List comprehension with explicit type conversion ensures each element is Python native type.

## Testing

### Test Coverage
All fixes verified via:

1. **Unit test**: `test_numpy_fix.py` (temporary, deleted after verification)
   - Created Component with numpy types
   - Verified conversion to Python types
   - Tested JSON serialization

2. **Integration tests**: `test_agent2_api.py`
   - 9/10 tests passing (1 skipped, requires full OCR)
   - Tests cover file upload, validation, response structure

3. **Manual test**: Uploaded actual PDF (Attention Is All You Need paper)
   - 3 diagrams detected
   - OCR extraction successful (118 text regions from page 3)
   - **Previously**: All 3 diagrams failed with numpy.int32 error
   - **Now**: Processing completes (0 successful due to other issues, but no numpy errors)

## Verification Commands

```bash
# Run Agent 2 tests
cd backend
python -m pytest tests/test_agent2_api.py -v

# Start backend
cd backend
uvicorn app.main:app --reload

# Check health
curl http://127.0.0.1:8000/api/agent2/health

# Test upload (from frontend)
# Navigate to http://localhost:5173/architecture
# Upload a PDF with diagrams
```

## Lessons Learned

### NumPy Type Incompatibility
- **NumPy types are NOT Python types**: `numpy.int32 ≠ int`
- **JSON serialization fails silently** until runtime
- **list() does NOT convert element types**: `list([np.int32(5)])` → `[numpy.int32(5)]`

### Best Practices for NumPy/OpenCV → Pydantic

1. **Always convert at source**:
   ```python
   # Good
   bbox = (int(x), int(y), int(w), int(h))
   
   # Bad
   bbox = (x, y, w, h)  # Might be numpy types!
   ```

2. **Use list comprehensions for arrays**:
   ```python
   # Good
   bbox=[int(x) for x in arr]
   
   # Bad
   bbox=list(arr)  # Elements still numpy types
   ```

3. **Check types explicitly in tests**:
   ```python
   assert all(isinstance(x, int) for x in bbox)
   ```

4. **Handle OpenCV format variations**:
   - Different OpenCV versions may return different shapes
   - Always inspect actual shape before unpacking

## Related Files

- `backend/app/services/architecture_extraction.py` - Component creation, line detection
- `backend/app/services/architecture_evidence.py` - Evidence builder
- `backend/tests/test_agent2_api.py` - Integration tests
- `docs/AGENT2_ARCHITECTURE_VERIFICATION.md` - Agent 2 documentation

## Status

✅ **FIXED** - All numpy serialization issues resolved
- Backend tests passing (9/10, 1 skipped)
- Frontend can upload PDFs without crashes
- JSON serialization works correctly

## Future Prevention

Consider adding type validation in Component/Evidence models:
```python
from pydantic import field_validator

class ComponentEvidence(BaseModel):
    bbox: list[int]
    
    @field_validator('bbox')
    def validate_bbox(cls, v):
        # Ensure all elements are Python int, not numpy
        if any(not isinstance(x, int) for x in v):
            raise ValueError("bbox must contain Python int types")
        return v
```

---

**Date Fixed**: 2026-09-24  
**Agent 2 Version**: 0.4.0
