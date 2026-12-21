"""
Architecture Diagram Verification Service — Agent 2.

Text-only LLM semantic verification of architecture diagrams against paper descriptions.

CRITICAL CONSTRAINT: The LLM receives ONLY structured JSON evidence + paper text.
It NEVER receives the original diagram image. This is a core research requirement.

Refactored from Experiment 3 research implementation.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from app.core.config import settings
from app.schemas.architecture import (
    ComponentMatch,
    StructuredEvidence,
    VerificationResult,
    VerificationStatus,
)
from app.services.llm_client import LLMClient, LLMClientError

logger = logging.getLogger(__name__)


class ArchitectureVerifier:
    """
    LLM-based semantic verification of architecture diagrams.
    
    Verifies whether extracted visual evidence is consistent with the
    paper's architecture description using text-only LLM reasoning.
    
    Usage:
        verifier = ArchitectureVerifier(llm_client)
        result = verifier.verify(structured_evidence, paper_description)
    """
    
    def __init__(self, llm_client: Optional[LLMClient] = None):
        """
        Initialize architecture verifier.
        
        Args:
            llm_client: LLM client instance (creates new if None)
        """
        self.llm = llm_client or LLMClient()
    
    def verify(
        self,
        evidence: StructuredEvidence,
        paper_text: str,
        diagram_caption: Optional[str] = None
    ) -> VerificationResult:
        """
        Verify diagram evidence against paper description.
        
        Args:
            evidence: Structured visual evidence from OCR/CV extraction
            paper_text: Relevant paper architecture description
            
        Returns:
            VerificationResult with semantic analysis
        """
        logger.info("Starting LLM verification")
        
        # Check if paper text is sufficient
        if not paper_text or len(paper_text.strip()) < 50:
            logger.warning("Insufficient paper text for verification")
            return self._insufficient_paper_text()
        
        # Check evidence quality
        if evidence.evidence_quality.overall < 0.3:
            logger.warning(f"Low evidence quality: {evidence.evidence_quality.overall}")
        
        # Truncate paper text to avoid token limits
        # Use first 3000 chars (roughly 850 tokens) to keep well under limit
        # This leaves room for larger evidence payloads
        max_paper_chars = 3000
        paper_text_truncated = paper_text[:max_paper_chars]
        if len(paper_text) > max_paper_chars:
            logger.info(f"Truncated paper text from {len(paper_text)} to {max_paper_chars} chars to fit token limit")
            paper_text_truncated += "\n\n[... document truncated for token limit ...]"
        
        # Build verification prompt
        prompt = self._build_verification_prompt(evidence, paper_text_truncated, diagram_caption)
        
        # Call LLM
        try:
            response = self.llm.chat_json(
                system_prompt=self._get_system_prompt(),
                user_prompt=prompt
            )
            
            # Parse and validate response
            result = self._parse_llm_response(response, evidence)
            logger.info(f"Verification complete: {result.status.value}")
            return result
            
        except LLMClientError as exc:
            logger.error(f"LLM verification failed: {exc}")
            return self._llm_error(str(exc))
        
        except Exception as exc:
            logger.exception(f"Unexpected verification error: {exc}")
            return self._llm_error("Unexpected verification error")
    
    def _get_system_prompt(self) -> str:
        """System prompt defining LLM role and constraints."""
        return """You are an expert at verifying architecture diagrams against paper descriptions.

CRITICAL CONSTRAINTS:
1. You are NOT viewing the actual diagram image
2. You are analyzing ONLY the structured visual evidence extracted by OCR and computer vision
3. OCR/CV evidence may be incomplete or contain errors
4. "Not detected" does NOT mean "absent" — it may be an extraction failure
5. **IMPORTANT**: A diagram may intentionally show only PART of an architecture

YOUR TASK:
Analyze whether the extracted diagram evidence is consistent with what this specific diagram claims to show.

CRITICAL: About "Potentially Missing" Components
- A paper may have MULTIPLE diagrams, each showing different aspects
- This diagram may intentionally focus on ONE part of the architecture
- Do NOT flag components as "missing" just because they're mentioned in the paper
- ONLY flag as "potentially missing" if:
  * The diagram's CAPTION suggests it should show this component
  * The surrounding TEXT explicitly claims this component is in THIS diagram
  * The component is central to what THIS diagram represents

Example (GOOD):
- Paper mentions "Encoder and Decoder"
- Diagram caption: "Multi-Head Attention Mechanism Detail"
- Extracted: "Attention", "Q", "K", "V"
- Result: CONSISTENT (diagram shows detail view, encoder/decoder not expected)

Example (BAD - Don't do this):
- Paper mentions "Encoder and Decoder"
- Diagram extracted: "Attention", "Q", "K", "V"
- Result: Missing encoder/decoder ❌ WRONG! This is likely a detail diagram

IMPORTANT: Only flag MEANINGFUL architectural inconsistencies. Minor differences, spelling variations, 
or slight naming differences should NOT be considered inconsistencies. Focus on:
- Significant missing components that THIS DIAGRAM claims to show
- Components that fundamentally contradict THIS DIAGRAM's purpose
- Major relationship mismatches within what's actually depicted

Do NOT flag as inconsistent or missing:
- Components mentioned in paper but not in this specific diagram
- Minor spelling variations (e.g., "Auth Service" vs "Authentication Service")
- OCR errors that don't change semantic meaning
- Missing minor/optional components
- Architectural elements shown in OTHER diagrams

OUTPUT FORMAT (strict JSON):
{
  "status": "consistent" | "inconsistent" | "insufficient_evidence",
  "status_reasoning": "Clear explanation focusing on THIS diagram's scope and purpose",
  "confidence": 0.0-1.0,
  "matched_components": [
    {
      "paper_name": "component this diagram shows",
      "diagram_component": "C1" or null,
      "confidence": 0.0-1.0,
      "reasoning": "why matched or not detected"
    }
  ],
  "potentially_missing": [
    {
      "component": "name",
      "reasoning": "why might be missing FROM THIS SPECIFIC DIAGRAM (be very conservative)"
    }
  ],
  "potentially_extra": [
    {
      "component": "C1",
      "text": "label",
      "reasoning": "why might be extra (only if contradicts THIS diagram's purpose)"
    }
  ],
  "relationship_findings": [
    {
      "finding": "description",
      "evidence": "supporting evidence or lack thereof"
    }
  ],
  "uncertain_findings": [
    "architecture finding about THIS diagram that cannot be confidently verified"
  ],
  "llm_reasoning": "detailed reasoning about THIS diagram's verification, acknowledging it may be a partial/detail view",
  "evidence_assessment": "assessment of whether evidence was sufficient for verifying THIS specific diagram"
}

VERIFICATION PRINCIPLES:
- Assume diagrams show PARTIAL views unless evidence suggests otherwise
- Use semantic matching (e.g., "FastAPl" OCR error → "FastAPI" in paper)
- Account for OCR uncertainty — don't assume missing = absent
- If connector detection is weak, acknowledge relationship uncertainty
- Status "consistent": THIS diagram's depicted components match its apparent purpose
- Status "inconsistent": ONLY for significant contradictions within what THIS diagram shows
- Status "insufficient_evidence": When extraction quality too low OR diagram scope unclear
- Be VERY conservative with "potentially_missing" — most diagrams don't show everything
"""
    
    def _build_verification_prompt(
        self,
        evidence: StructuredEvidence,
        paper_text: str,
        diagram_caption: Optional[str] = None
    ) -> str:
        """
        Build user prompt with evidence and paper description.
        
        Args:
            evidence: Structured visual evidence
            paper_text: Paper architecture description
            
        Returns:
            Formatted prompt string
        """
        system_prompt = self._get_system_prompt()
        
        # Summarize evidence to avoid token limits
        summarized_evidence = self._summarize_evidence(evidence)
        evidence_json = json.dumps(summarized_evidence, indent=2)
        
        # Estimate tokens (rough: 1 token ≈ 3.5 characters for English)
        # Using conservative estimate to avoid hitting limits
        system_tokens = len(system_prompt) // 3
        paper_tokens = len(paper_text) // 3
        evidence_tokens = len(evidence_json) // 3
        response_buffer = 1500  # Reserve for LLM response
        
        total_estimate = system_tokens + paper_tokens + evidence_tokens + response_buffer
        logger.info(
            f"Token estimate: system={system_tokens}, paper={paper_tokens}, "
            f"evidence={evidence_tokens}, response={response_buffer}, "
            f"total={total_estimate}"
        )
        
        # AGGRESSIVE adaptive reduction to stay well under limit
        # Target: 6000 tokens max (leaves 2000 token safety margin for 8000 limit)
        target_tokens = 6000
        
        if total_estimate > target_tokens:
            logger.warning(f"Token estimate ({total_estimate}) exceeds target ({target_tokens}). Applying aggressive reduction.")
            
            reduction_needed = total_estimate - target_tokens
            
            # Step 1: Reduce paper text aggressively (largest variable component)
            if paper_tokens > 600:
                # Keep max 600 tokens for paper text (~1800 chars)
                target_paper_tokens = max(600, paper_tokens - (reduction_needed // 2))
                new_paper_len = int(len(paper_text) * target_paper_tokens / paper_tokens)
                paper_text = paper_text[:new_paper_len]
                if len(paper_text) < len(paper_text):
                    paper_text += "\n\n[... truncated for token limit ...]"
                paper_tokens_new = len(paper_text) // 3
                reduction_achieved = paper_tokens - paper_tokens_new
                reduction_needed -= reduction_achieved
                paper_tokens = paper_tokens_new
                logger.info(f"Reduced paper text to {len(paper_text)} chars (~{paper_tokens} tokens)")
            
            # Step 2: Reduce components aggressively
            if reduction_needed > 0:
                current_comp_count = len(summarized_evidence.get("components", []))
                
                # Calculate target component count
                # Each component is roughly 30-50 tokens in JSON
                avg_tokens_per_comp = 40
                comps_to_remove = max(0, reduction_needed // avg_tokens_per_comp)
                target_count = max(10, current_comp_count - comps_to_remove)
                
                if target_count < current_comp_count:
                    logger.info(f"Reducing components from {current_comp_count} to {target_count}")
                    summarized_evidence = self._summarize_evidence(evidence, max_components=target_count)
                    evidence_json = json.dumps(summarized_evidence, indent=2)
                    evidence_tokens = len(evidence_json) // 3
                    reduction_needed -= (current_comp_count - target_count) * avg_tokens_per_comp
            
            # Step 3: If STILL over, reduce components to minimum
            total_estimate = system_tokens + paper_tokens + evidence_tokens + response_buffer
            if total_estimate > target_tokens:
                logger.error(
                    f"Still over limit after reduction ({total_estimate} tokens). "
                    f"Reducing to minimum 10 components."
                )
                summarized_evidence = self._summarize_evidence(evidence, max_components=10)
                evidence_json = json.dumps(summarized_evidence, indent=2)
                evidence_tokens = len(evidence_json) // 3
            
            # Final check
            total_estimate = system_tokens + paper_tokens + evidence_tokens + response_buffer
            logger.info(f"After reduction: total estimate = {total_estimate} tokens")
        
        prompt = f"""# Paper Architecture Description

{paper_text}

---

# Diagram Context

**Diagram Caption**: {diagram_caption if diagram_caption else "No caption available"}

This specific diagram may be a detail view, partial view, or one of multiple diagrams in the paper.
Consider what THIS diagram appears to focus on based on its extracted components and caption.

---

# Extracted Diagram Evidence

The following structured evidence was extracted from an architecture diagram using OCR and computer vision:

```json
{evidence_json}
```

---

# Verification Task

Verify whether THIS SPECIFIC DIAGRAM's evidence is consistent with what it appears to represent.

CRITICAL REMINDERS:
- This may be ONE of multiple diagrams (detail view, not complete architecture)
- Only verify what THIS diagram claims to show
- Don't flag "missing" components that may be in other diagrams
- Focus on whether the DEPICTED components match the diagram's apparent purpose

Provide your analysis in strict JSON format as specified in the system prompt.
"""
        
        return prompt
    
    def _summarize_evidence(
        self, 
        evidence: StructuredEvidence,
        max_components: int = 20
    ) -> dict[str, Any]:
        """
        Summarize evidence to reduce token usage.
        
        Strategy:
        1. Deduplicate components by normalized text (keep highest confidence)
        2. Filter to labeled components with OCR confidence > 0.3
        3. Take top N unique components by confidence (adaptive)
        4. Remove detailed bbox info
        
        Args:
            evidence: Full structured evidence
            max_components: Maximum components to include (default 20, reduced from 30 for better token efficiency)
            
        Returns:
            Summarized evidence dict
        """
        # Step 1: Deduplicate by normalized text
        # Keep only the highest confidence instance of each unique text
        dedup_map = {}
        for comp in evidence.components:
            if not comp.raw_text or comp.ocr_confidence <= 0.3:
                continue  # Skip unlabeled or low-confidence
            
            norm_text = comp.normalized_text.lower().strip()
            if not norm_text:
                continue
            
            # Keep highest confidence instance
            if norm_text not in dedup_map or comp.ocr_confidence > dedup_map[norm_text].ocr_confidence:
                dedup_map[norm_text] = comp
        
        unique_components = list(dedup_map.values())
        
        # Step 2: Sort by confidence and take top N (adaptive)
        unique_components.sort(key=lambda c: c.ocr_confidence, reverse=True)
        top_components = unique_components[:max_components]
        
        # Step 3: Convert to simplified dicts (no bbox details)
        component_summary = []
        for comp in top_components:
            component_summary.append({
                "id": comp.id,
                "text": comp.raw_text,
                "normalized": comp.normalized_text,
                "region": comp.visual_region,
                "ocr_confidence": round(comp.ocr_confidence, 2)
            })
        
        # Step 4: Keep all connections (usually not many)
        connection_summary = [
            {
                "source": conn.source,
                "target": conn.target,
                "direction": conn.direction,
                "confidence": round(conn.confidence, 2)
            }
            for conn in evidence.connections
        ]
        
        # Build summarized evidence
        summarized = {
            "diagram": evidence.diagram,
            "extraction_summary": {
                **evidence.extraction_summary,
                "original_components": len(evidence.components),
                "unique_labeled_components": len(unique_components),
                "shown_components": len(top_components),
                "deduplication_note": f"Removed {len(evidence.components) - len(unique_components)} duplicate/unlabeled components"
            },
            "components": component_summary,
            "connections": connection_summary,
            "evidence_quality": {
                "ocr": round(evidence.evidence_quality.ocr, 2),
                "components": round(evidence.evidence_quality.components, 2),
                "connectivity": round(evidence.evidence_quality.connectivity, 2),
                "overall": round(evidence.evidence_quality.overall, 2)
            },
            "extraction_warnings": evidence.extraction_warnings
        }
        
        logger.info(
            f"Evidence summarized: {len(evidence.components)} total → "
            f"{len(unique_components)} unique → {len(top_components)} shown "
            f"(removed {len(evidence.components) - len(unique_components)} duplicates)"
        )
        
        return summarized
    
    def _parse_llm_response(
        self,
        response: dict[str, Any],
        evidence: StructuredEvidence
    ) -> VerificationResult:
        """
        Parse and validate LLM JSON response into VerificationResult.
        
        Args:
            response: LLM JSON response
            evidence: Original evidence (for fallback)
            
        Returns:
            VerificationResult object
        """
        try:
            # Parse status
            status_str = response.get("status", "insufficient_evidence")
            try:
                status = VerificationStatus(status_str)
            except ValueError:
                logger.warning(f"Invalid status '{status_str}', using insufficient_evidence")
                status = VerificationStatus.INSUFFICIENT_EVIDENCE
            
            # Map status to label
            status_label_map = {
                VerificationStatus.CONSISTENT: "CONSISTENT",
                VerificationStatus.INCONSISTENT: "INCONSISTENT",
                VerificationStatus.INSUFFICIENT_EVIDENCE: "INSUFFICIENT EVIDENCE",
                VerificationStatus.LLM_ERROR: "LLM ERROR"
            }
            status_label = status_label_map.get(status, "INSUFFICIENT EVIDENCE")
            
            # Get status reasoning
            status_reasoning = response.get(
                "status_reasoning",
                self._generate_default_reasoning(status)
            )
            
            # Parse confidence
            confidence = float(response.get("confidence", 0.5))
            confidence = max(0.0, min(1.0, confidence))
            
            # Parse matched components
            matched_components = []
            for match_data in response.get("matched_components", []):
                matched_components.append(ComponentMatch(
                    paper_name=match_data.get("paper_name", "unknown"),
                    diagram_component=match_data.get("diagram_component"),
                    confidence=float(match_data.get("confidence", 0.5)),
                    reasoning=match_data.get("reasoning", "")
                ))
            
            # Parse other fields
            potentially_missing = response.get("potentially_missing", [])
            potentially_extra = response.get("potentially_extra", [])
            relationship_findings = response.get("relationship_findings", [])
            uncertain_findings = response.get("uncertain_findings", [])
            llm_reasoning = response.get("llm_reasoning", "No reasoning provided")
            evidence_assessment = response.get("evidence_assessment", "Evidence quality not assessed")
            
            return VerificationResult(
                status=status,
                status_label=status_label,
                status_reasoning=status_reasoning,
                confidence=confidence,
                matched_components=matched_components,
                potentially_missing=potentially_missing,
                potentially_extra=potentially_extra,
                relationship_findings=relationship_findings,
                uncertain_findings=uncertain_findings,
                llm_reasoning=llm_reasoning,
                evidence_assessment=evidence_assessment,
                llm_error=None  # No error if we got here
            )
            
        except Exception as exc:
            logger.error(f"Failed to parse LLM response: {exc}")
            logger.debug(f"Raw response: {response}")
            return self._llm_error(f"Failed to parse LLM response: {exc}")
    
    def _generate_default_reasoning(self, status: VerificationStatus) -> str:
        """Generate default reasoning when LLM doesn't provide it."""
        reasoning_map = {
            VerificationStatus.CONSISTENT: "The extracted diagram components generally match the paper's architecture description without meaningful conflicts.",
            VerificationStatus.INCONSISTENT: "Significant architectural inconsistencies were detected between the diagram and paper description.",
            VerificationStatus.INSUFFICIENT_EVIDENCE: "The extracted evidence quality is too low to confidently verify the architecture.",
            VerificationStatus.LLM_ERROR: "Verification could not be completed due to a technical error."
        }
        return reasoning_map.get(status, "Unable to determine verification status.")
    
    def _insufficient_paper_text(self) -> VerificationResult:
        """Return result for insufficient paper text."""
        return VerificationResult(
            status=VerificationStatus.INSUFFICIENT_EVIDENCE,
            status_label="INSUFFICIENT EVIDENCE",
            status_reasoning="The paper architecture description is too brief to perform meaningful verification.",
            confidence=0.0,
            matched_components=[],
            potentially_missing=[],
            potentially_extra=[],
            relationship_findings=[],
            uncertain_findings=[],
            llm_reasoning="Cannot verify: paper architecture description is too short or missing.",
            evidence_assessment="Verification not attempted due to insufficient paper text.",
            llm_error=None
        )
    
    def _llm_error(self, error_msg: str) -> VerificationResult:
        """Return result for LLM error - clearly separated from architecture findings."""
        return VerificationResult(
            status=VerificationStatus.LLM_ERROR,
            status_label="LLM ERROR",
            status_reasoning=f"Verification could not be completed due to an LLM/API technical error. This is NOT an architecture finding.",
            confidence=0.0,
            matched_components=[],
            potentially_missing=[],
            potentially_extra=[],
            relationship_findings=[],
            uncertain_findings=[],  # Keep empty - LLM errors are NOT architecture findings
            llm_reasoning="LLM verification was not completed due to technical error.",
            evidence_assessment="Verification not completed due to technical error.",
            llm_error=error_msg  # Store error separately
        )
