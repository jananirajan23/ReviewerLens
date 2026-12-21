# Ground Truth Annotations

## Purpose

Manual annotations for evaluating verification accuracy.

Each test case needs:
1. Diagram image
2. Paper text describing architecture
3. Ground truth annotation

## Annotation Format

```json
{
  "diagram_file": "01_simple_3component.png",
  "expected_components": [
    "Component A",
    "Component B",
    "Component C"
  ],
  "expected_relationships": [
    {"source": "Component A", "target": "Component B"},
    {"source": "Component B", "target": "Component C"}
  ],
  "paper_description": "The system consists of...",
  "expected_status": "CONSISTENT",
  "expected_findings": {
    "missing_components": [],
    "extra_components": [],
    "relationship_mismatches": []
  },
  "notes": "Simple 3-component linear flow"
}
```

## Test Cases

For the verification study, we need test cases that include:

1. **Consistent diagrams**: Diagram matches paper description
2. **Missing component**: Paper mentions component not in diagram
3. **Extra component**: Diagram shows component not mentioned in paper
4. **Relationship mismatch**: Different flow/connections
5. **Naming variation**: Same components, different names
6. **Poor OCR quality**: Low quality image
7. **Complex multi-component**: Many components and relationships

## Creating Ground Truth

For each diagram from the baseline experiment:

1. Manually identify all components visible in diagram
2. Create a mock paper description
3. Annotate expected matches
4. Mark any intentional inconsistencies
5. Note any ambiguities

This allows quantitative evaluation of:
- Component detection precision/recall
- Matching accuracy
- Missing component detection precision/recall
- Extra component detection precision/recall
- Overall verification accuracy
