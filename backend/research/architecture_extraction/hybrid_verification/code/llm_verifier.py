"""
LLM-based semantic verification.
Uses text-based LLM to verify architecture consistency using structured evidence.
NO image input - only text/JSON.
"""
import json
import os
from typing import Dict, Any, Optional


class LLMVerifier:
    """Verify architecture diagrams using text-based LLM reasoning."""
    
    def __init__(self, api_key: Optional[str] = None, model: str = "gpt-4", provider: str = "auto"):
        """
        Initialize LLM verifier.
        
        Args:
            api_key: API key (or None to use env var)
            model: Model name
            provider: "openai", "groq", or "auto" to detect from key
        """
        # Try multiple environment variable names
        self.api_key = (
            api_key or 
            os.getenv("LLM_API_KEY") or 
            os.getenv("OPENAI_API_KEY")
        )
        
        # Detect provider from API key prefix if auto
        if provider == "auto" and self.api_key:
            if self.api_key.startswith("gsk_"):
                provider = "groq"
                # Use Groq model if not specified
                if model == "gpt-4":
                    model = os.getenv("LLM_MODEL", "llama3-70b-8192")
            elif self.api_key.startswith("sk-"):
                provider = "openai"
            else:
                provider = "openai"  # Default
        
        self.model = model
        self.provider = provider
        
        # Try to import and initialize client
        try:
            if provider == "groq":
                from groq import Groq
                if self.api_key:
                    self.client = Groq(api_key=self.api_key)
                    self.llm_available = True
                    print(f"LLM Verifier initialized with Groq model: {self.model}")
                else:
                    self.llm_available = False
                    print("Warning: No API key - LLM verification disabled")
            else:  # openai
                from openai import OpenAI
                if self.api_key:
                    self.client = OpenAI(api_key=self.api_key)
                    self.llm_available = True
                    print(f"LLM Verifier initialized with OpenAI model: {self.model}")
                else:
                    self.llm_available = False
                    print("Warning: No API key - LLM verification disabled")
        except ImportError as e:
            self.llm_available = False
            print(f"Warning: Required package not installed ({provider}) - LLM verification disabled")
    
    def verify(
        self,
        evidence: Dict[str, Any],
        paper_text: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Verify architecture using LLM.
        
        Args:
            evidence: Structured diagram evidence
            paper_text: Paper architecture description (can override evidence)
            
        Returns:
            Verification result dictionary
        """
        # Use paper text from evidence if not provided
        if not paper_text:
            paper_text = evidence.get("paper_architecture_description", "")
        
        if not paper_text:
            return self._insufficient_paper_text()
        
        # Build prompt
        prompt = self._build_verification_prompt(evidence, paper_text)
        
        # Call LLM (if available)
        if self.llm_available:
            try:
                response = self._call_llm(prompt)
                result = json.loads(response)
                return result
            except Exception as e:
                print(f"LLM call failed: {e}")
                return self._llm_error(str(e))
        else:
            # Return mock result for testing
            return self._mock_verification(evidence, paper_text)
    
    def _build_verification_prompt(
        self,
        evidence: Dict[str, Any],
        paper_text: str
    ) -> str:
        """
        Build verification prompt for LLM.
        
        Args:
            evidence: Structured evidence
            paper_text: Paper description
            
        Returns:
            Prompt string
        """
        prompt = f"""You are verifying whether an architecture diagram is consistent with the architecture described in a research paper.

CRITICAL INSTRUCTIONS:

1. You are NOT viewing the diagram image.
2. You are reasoning ONLY over extracted evidence from OCR and computer vision.
3. The evidence may be incomplete or uncertain.
4. NOT DETECTED ≠ ABSENT
5. Do not assume undetected components are missing.
6. Do not assume absence of connections means no relationship.
7. Base conclusions ONLY on supplied evidence.
8. Clearly distinguish: verified consistency, potential inconsistency, insufficient evidence.

PAPER ARCHITECTURE DESCRIPTION:
{paper_text}

EXTRACTED DIAGRAM EVIDENCE:
{json.dumps(evidence, indent=2)}

TASK:

1. Identify components explicitly described in the paper.
2. Identify components detected in the diagram evidence.
3. Match equivalent component names (handle abbreviations, synonyms, OCR errors).
4. Identify components in paper without corresponding diagram evidence.
5. Identify diagram components not supported by paper description.
6. Compare relationships described in paper with detected connections.
7. Identify potential relationship inconsistencies.

IMPORTANT UNCERTAINTY HANDLING:
- If OCR confidence is low, treat component as uncertain.
- If no connections detected, report "insufficient connectivity evidence" NOT "no connections".
- If evidence quality is low, use "INSUFFICIENT_EVIDENCE" status.
- Never upgrade uncertain evidence to certainty.
- Every finding must reference specific evidence.

RETURN STRUCTURED JSON:

{{
  "component_analysis": {{
    "matched": [
      {{
        "paper_component": "component name from paper",
        "diagram_component": "component ID and label from diagram",
        "confidence": 0.0-1.0,
        "reasoning": "why they match"
      }}
    ],
    "potentially_missing": [
      {{
        "paper_component": "component in paper",
        "reasoning": "why it might be missing (but acknowledge detection uncertainty)"
      }}
    ],
    "potentially_extra": [
      {{
        "diagram_component": "component in diagram",
        "reasoning": "why it might be extra (but acknowledge paper might not describe everything)"
      }}
    ],
    "uncertain": [
      {{
        "component": "component ID or name",
        "reasoning": "why uncertain"
      }}
    ]
  }},
  
  "relationship_analysis": {{
    "matched": [
      {{
        "paper_relationship": "A → B from paper",
        "diagram_connection": "connection from evidence",
        "confidence": 0.0-1.0
      }}
    ],
    "potential_mismatches": [
      {{
        "description": "mismatch description",
        "evidence": "specific evidence"
      }}
    ],
    "uncertain": [
      {{
        "relationship": "relationship description",
        "reasoning": "why uncertain"
      }}
    ]
  }},
  
  "evidence_quality_assessment": {{
    "component_evidence": 0.0-1.0,
    "relationship_evidence": 0.0-1.0,
    "overall": 0.0-1.0,
    "notes": "quality assessment"
  }},
  
  "verification": {{
    "status": "CONSISTENT | POTENTIAL_INCONSISTENCY | INSUFFICIENT_EVIDENCE",
    "confidence": 0.0-1.0,
    "reasoning": [
      "evidence-based reason 1",
      "evidence-based reason 2"
    ]
  }}
}}

Return ONLY valid JSON. No additional text."""
        
        return prompt
    
    def _call_llm(self, prompt: str) -> str:
        """
        Call OpenAI API.
        
        Args:
            prompt: Verification prompt
            
        Returns:
            LLM response (JSON string)
        """
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": "You are an expert at analyzing architecture diagrams and comparing them with textual descriptions. You always return valid JSON."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.1,  # Low temperature for consistency
            max_tokens=2000
        )
        
        return response.choices[0].message.content
    
    def _mock_verification(
        self,
        evidence: Dict[str, Any],
        paper_text: str
    ) -> Dict[str, Any]:
        """
        Generate mock verification for testing (when LLM not available).
        
        Args:
            evidence: Structured evidence
            paper_text: Paper text
            
        Returns:
            Mock verification result
        """
        components = evidence.get("components", [])
        connections = evidence.get("connections", [])
        
        labeled_comps = [c for c in components if c.get("raw_text")]
        
        # Simple heuristic matching
        matched = []
        for comp in labeled_comps:
            matched.append({
                "paper_component": "matched in paper",
                "diagram_component": f"{comp['id']}: {comp['raw_text']}",
                "confidence": comp.get("component_confidence", 0.5),
                "reasoning": "Mock matching (LLM not available)"
            })
        
        return {
            "component_analysis": {
                "matched": matched,
                "potentially_missing": [],
                "potentially_extra": [],
                "uncertain": []
            },
            "relationship_analysis": {
                "matched": [],
                "potential_mismatches": [],
                "uncertain": [
                    {
                        "relationship": "all relationships",
                        "reasoning": "Insufficient connectivity evidence"
                    }
                ]
            },
            "evidence_quality_assessment": {
                "component_evidence": evidence.get("evidence_quality", {}).get("components", 0.5),
                "relationship_evidence": evidence.get("evidence_quality", {}).get("connectivity", 0.0),
                "overall": evidence.get("evidence_quality", {}).get("overall", 0.3),
                "notes": "Mock assessment - LLM not available"
            },
            "verification": {
                "status": "INSUFFICIENT_EVIDENCE",
                "confidence": 0.3,
                "reasoning": [
                    "MOCK RESULT: OpenAI API not available",
                    f"Detected {len(labeled_comps)} labeled components",
                    f"Detected {len(connections)} connections",
                    "Cannot perform semantic matching without LLM"
                ]
            }
        }
    
    def _insufficient_paper_text(self) -> Dict[str, Any]:
        """Return result for missing paper text."""
        return {
            "component_analysis": {
                "matched": [],
                "potentially_missing": [],
                "potentially_extra": [],
                "uncertain": []
            },
            "relationship_analysis": {
                "matched": [],
                "potential_mismatches": [],
                "uncertain": []
            },
            "evidence_quality_assessment": {
                "component_evidence": 0.0,
                "relationship_evidence": 0.0,
                "overall": 0.0,
                "notes": "No paper architecture description provided"
            },
            "verification": {
                "status": "INSUFFICIENT_EVIDENCE",
                "confidence": 0.0,
                "reasoning": [
                    "No paper architecture description provided",
                    "Cannot verify without paper context"
                ]
            }
        }
    
    def _llm_error(self, error_msg: str) -> Dict[str, Any]:
        """Return result for LLM error."""
        return {
            "component_analysis": {
                "matched": [],
                "potentially_missing": [],
                "potentially_extra": [],
                "uncertain": []
            },
            "relationship_analysis": {
                "matched": [],
                "potential_mismatches": [],
                "uncertain": []
            },
            "evidence_quality_assessment": {
                "component_evidence": 0.0,
                "relationship_evidence": 0.0,
                "overall": 0.0,
                "notes": f"LLM verification failed: {error_msg}"
            },
            "verification": {
                "status": "INSUFFICIENT_EVIDENCE",
                "confidence": 0.0,
                "reasoning": [
                    "LLM verification failed",
                    error_msg
                ]
            }
        }


def test_llm_verifier():
    """Test LLM verifier with sample evidence."""
    # Sample evidence
    evidence = {
        "diagram": {
            "page": 1,
            "image_width": 900,
            "image_height": 650
        },
        "components": [
            {
                "id": "C1",
                "raw_text": "React",
                "normalized_text": "react",
                "bbox": [100, 120, 120, 50],
                "ocr_confidence": 0.97,
                "component_confidence": 0.95
            },
            {
                "id": "C2",
                "raw_text": "FastAPI",
                "normalized_text": "fastapi",
                "bbox": [300, 120, 130, 50],
                "ocr_confidence": 0.94,
                "component_confidence": 0.92
            },
            {
                "id": "C3",
                "raw_text": "PostgreSQL",
                "normalized_text": "postgresql",
                "bbox": [500, 220, 150, 50],
                "ocr_confidence": 0.96,
                "component_confidence": 0.94
            }
        ],
        "connections": [
            {
                "source": "C1",
                "target": "C2",
                "direction": "forward",
                "confidence": 0.88
            }
        ],
        "evidence_quality": {
            "ocr": 0.96,
            "components": 1.0,
            "connectivity": 0.88,
            "overall": 0.94
        }
    }
    
    paper_text = """
    The proposed web application architecture consists of three main components:
    the Frontend user interface implemented with React, the API Server built with FastAPI
    which handles business logic, and the PostgreSQL Database for persistent storage.
    User requests flow from the Frontend to the API Server, which then queries the
    Database for data retrieval and storage operations.
    """
    
    # Test verifier
    verifier = LLMVerifier()  # Will use mock if no API key
    result = verifier.verify(evidence, paper_text)
    
    print("=== LLM VERIFICATION RESULT ===")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    test_llm_verifier()
