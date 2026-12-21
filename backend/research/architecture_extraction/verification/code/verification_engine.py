"""
Core verification engine - compares diagram with paper claims.
Detects missing components, extra components, and inconsistencies.
"""
from typing import List, Set, Dict, Optional
from verification_models import (
    VerificationResult, DiagramComponent, DiagramRelationship,
    PaperArchitectureClaim, ComponentMatch, VerificationStatus,
    ConfidenceLevel, FindingSeverity
)
from text_normalizer import TextNormalizer


class VerificationEngine:
    """Verify diagram consistency with paper description."""
    
    def __init__(self, match_threshold: float = 0.7):
        """
        Initialize verification engine.
        
        Args:
            match_threshold: Minimum similarity for component matching
        """
        self.normalizer = TextNormalizer()
        self.match_threshold = match_threshold
    
    def verify(
        self,
        diagram_components: List[DiagramComponent],
        diagram_relationships: List[DiagramRelationship],
        paper_claims: List[PaperArchitectureClaim],
        document_name: str,
        diagram_page: int
    ) -> VerificationResult:
        """
        Perform verification.
        
        Args:
            diagram_components: Components detected in diagram
            diagram_relationships: Relationships detected in diagram
            paper_claims: Architecture claims from paper
            document_name: Document filename
            diagram_page: Page number of diagram
            
        Returns:
            Complete verification result
        """
        result = VerificationResult(
            document_name=document_name,
            diagram_page=diagram_page,
            diagram_components=diagram_components,
            diagram_relationships=diagram_relationships,
            paper_claims=paper_claims
        )
        
        # Extract all paper components
        paper_components = self._extract_all_paper_components(paper_claims)
        
        # Match components
        result.matched_components = self._match_components(
            diagram_components, paper_components
        )
        
        # Check for missing components
        self._check_missing_components(result, paper_components)
        
        # Check for extra components
        self._check_extra_components(result, paper_components)
        
        # Check relationship consistency
        if diagram_relationships:
            self._check_relationship_consistency(result, paper_claims)
        
        # Check for naming variations
        self._check_naming_variations(result, paper_components)
        
        # Calculate overall status
        self._calculate_overall_status(result)
        
        # Calculate statistics
        result.calculate_statistics()
        
        return result
    
    def _extract_all_paper_components(
        self,
        paper_claims: List[PaperArchitectureClaim]
    ) -> Set[str]:
        """Extract unique components from paper claims."""
        components = set()
        for claim in paper_claims:
            components.update(claim.components_mentioned)
        return components
    
    def _match_components(
        self,
        diagram_components: List[DiagramComponent],
        paper_components: Set[str]
    ) -> List[ComponentMatch]:
        """Match diagram components to paper components."""
        matches = []
        
        for diag_comp in diagram_components:
            # Try to find best match in paper components
            best_match = self.normalizer.find_best_match(
                diag_comp.label,
                list(paper_components),
                threshold=self.match_threshold
            )
            
            if best_match:
                paper_name, similarity, method = best_match
                
                match = ComponentMatch(
                    paper_name=paper_name,
                    diagram_name=diag_comp.label,
                    normalized_name=diag_comp.normalized_label,
                    match_confidence=similarity,
                    match_method=method
                )
                matches.append(match)
        
        return matches
    
    def _check_missing_components(
        self,
        result: VerificationResult,
        paper_components: Set[str]
    ):
        """Check for components mentioned in paper but not found in diagram."""
        # Get diagram component labels
        diagram_labels = {comp.normalized_label for comp in result.diagram_components}
        
        # Get matched paper components
        matched_paper = {match.paper_name for match in result.matched_components}
        
        # Find unmatched paper components
        for paper_comp in paper_components:
            if paper_comp not in matched_paper:
                # Check if it might be in diagram but not matched
                normalized_paper = self.normalizer.normalize(paper_comp)
                
                # High confidence missing
                if normalized_paper not in diagram_labels:
                    # Check OCR quality to determine confidence
                    avg_ocr_conf = self._calculate_average_ocr_confidence(result)
                    
                    confidence = ConfidenceLevel.HIGH if avg_ocr_conf > 0.8 else ConfidenceLevel.MEDIUM
                    
                    result.add_finding(
                        finding_type="missing_component",
                        description=f"Component '{paper_comp}' mentioned in paper but not detected in diagram",
                        severity=FindingSeverity.MODERATE,
                        confidence=confidence,
                        evidence={
                            "paper_component": paper_comp,
                            "diagram_search": "not found",
                            "average_ocr_confidence": avg_ocr_conf
                        }
                    )
                else:
                    # Might be present but low matching confidence
                    result.add_finding(
                        finding_type="uncertain_match",
                        description=f"Component '{paper_comp}' may be present but match confidence below threshold",
                        severity=FindingSeverity.INFORMATIONAL,
                        confidence=ConfidenceLevel.LOW,
                        evidence={
                            "paper_component": paper_comp,
                            "possible_diagram_matches": [
                                comp.label for comp in result.diagram_components
                                if normalized_paper in comp.normalized_label or
                                   comp.normalized_label in normalized_paper
                            ]
                        }
                    )
    
    def _check_extra_components(
        self,
        result: VerificationResult,
        paper_components: Set[str]
    ):
        """Check for components in diagram but not mentioned in paper."""
        # Get matched diagram components
        matched_diagram = {match.diagram_name for match in result.matched_components}
        
        # Find unmatched diagram components
        for diag_comp in result.diagram_components:
            if diag_comp.label not in matched_diagram:
                # Check if it's a generic label or diagram artifact
                if self._is_likely_artifact(diag_comp.label):
                    continue
                
                # Determine confidence based on OCR quality
                confidence = ConfidenceLevel.HIGH if diag_comp.ocr_confidence > 0.85 else ConfidenceLevel.MEDIUM
                
                result.add_finding(
                    finding_type="extra_component",
                    description=f"Component '{diag_comp.label}' detected in diagram but not found in paper description",
                    severity=FindingSeverity.MINOR,
                    confidence=confidence,
                    evidence={
                        "diagram_component": diag_comp.label,
                        "ocr_confidence": diag_comp.ocr_confidence,
                        "paper_search": "not found"
                    }
                )
    
    def _check_relationship_consistency(
        self,
        result: VerificationResult,
        paper_claims: List[PaperArchitectureClaim]
    ):
        """Check if relationships are consistent between diagram and paper."""
        # Extract paper relationships
        paper_relationships = []
        for claim in paper_claims:
            paper_relationships.extend(claim.relationships_mentioned)
        
        if not paper_relationships:
            return  # No relationships to check
        
        # For each paper relationship, check if it exists in diagram
        for paper_rel in paper_relationships:
            source = paper_rel["source"]
            target = paper_rel["target"]
            
            # Try to find matching relationship in diagram
            found = False
            for diag_rel in result.diagram_relationships:
                # Need to normalize names for comparison
                if (self._components_match(source, diag_rel.source) and
                    self._components_match(target, diag_rel.target)):
                    found = True
                    break
            
            if not found and result.diagram_relationships:
                # Relationship mentioned in paper but not detected in diagram
                # Only report if we have relationship evidence in general
                result.add_finding(
                    finding_type="relationship_mismatch",
                    description=f"Relationship '{source}' → '{target}' described in paper but not clearly visible in diagram",
                    severity=FindingSeverity.INFORMATIONAL,
                    confidence=ConfidenceLevel.LOW,  # Connector detection is weak
                    evidence={
                        "paper_relationship": {"source": source, "target": target},
                        "note": "Connector detection has limited reliability"
                    }
                )
    
    def _check_naming_variations(
        self,
        result: VerificationResult,
        paper_components: Set[str]
    ):
        """Check for potential naming variations that might indicate matches."""
        for diag_comp in result.diagram_components:
            # Skip if already matched
            if any(m.diagram_name == diag_comp.label for m in result.matched_components):
                continue
            
            # Look for possible variations with lower threshold
            possible_matches = []
            for paper_comp in paper_components:
                similarity, method = self.normalizer.calculate_similarity(
                    diag_comp.label, paper_comp
                )
                if 0.4 <= similarity < self.match_threshold:
                    possible_matches.append((paper_comp, similarity, method))
            
            if possible_matches:
                # Sort by similarity
                possible_matches.sort(key=lambda x: x[1], reverse=True)
                best = possible_matches[0]
                
                result.add_finding(
                    finding_type="possible_naming_variation",
                    description=f"'{diag_comp.label}' in diagram might refer to '{best[0]}' in paper",
                    severity=FindingSeverity.INFORMATIONAL,
                    confidence=ConfidenceLevel.LOW,
                    evidence={
                        "diagram_name": diag_comp.label,
                        "paper_name": best[0],
                        "similarity": best[1],
                        "method": best[2]
                    }
                )
    
    def _components_match(self, name1: str, name2: str) -> bool:
        """Check if two component names match."""
        similarity, _ = self.normalizer.calculate_similarity(name1, name2)
        return similarity >= self.match_threshold
    
    def _is_likely_artifact(self, label: str) -> bool:
        """Check if label is likely a diagram artifact, not a component."""
        artifacts = [
            'figure', 'fig', 'diagram', 'architecture', 'system',
            'proposed', 'framework', 'model', 'approach'
        ]
        label_lower = label.lower()
        return any(art in label_lower for art in artifacts) and len(label.split()) <= 2
    
    def _calculate_average_ocr_confidence(
        self,
        result: VerificationResult
    ) -> float:
        """Calculate average OCR confidence from diagram components."""
        if not result.diagram_components:
            return 0.0
        
        total = sum(comp.ocr_confidence for comp in result.diagram_components)
        return total / len(result.diagram_components)
    
    def _calculate_overall_status(self, result: VerificationResult):
        """Calculate overall verification status and confidence."""
        # Count findings by severity
        critical_count = sum(
            1 for f in result.findings
            if f.severity == FindingSeverity.CRITICAL
        )
        moderate_count = sum(
            1 for f in result.findings
            if f.severity == FindingSeverity.MODERATE
        )
        
        # Calculate overall confidence
        if not result.diagram_components and not result.paper_claims:
            result.overall_status = VerificationStatus.INSUFFICIENT_EVIDENCE
            result.overall_confidence = 0.0
            return
        
        # Base confidence on match rate
        if result.paper_claims:
            paper_comp_count = len(self._extract_all_paper_components(result.paper_claims))
            if paper_comp_count > 0:
                match_rate = len(result.matched_components) / paper_comp_count
            else:
                match_rate = 0.0
        else:
            match_rate = 0.0
        
        # Determine status
        if critical_count > 0 or moderate_count >= 2:
            result.overall_status = VerificationStatus.POTENTIAL_INCONSISTENCY
            result.overall_confidence = min(0.8, match_rate)
        elif moderate_count > 0:
            result.overall_status = VerificationStatus.POTENTIAL_INCONSISTENCY
            result.overall_confidence = min(0.6, match_rate)
        elif len(result.findings) == 0 and match_rate >= 0.7:
            result.overall_status = VerificationStatus.CONSISTENT
            result.overall_confidence = match_rate
        elif match_rate < 0.5 or len(result.diagram_components) < 2:
            result.overall_status = VerificationStatus.INSUFFICIENT_EVIDENCE
            result.overall_confidence = match_rate * 0.5
        else:
            result.overall_status = VerificationStatus.CONSISTENT
            result.overall_confidence = match_rate * 0.9


def test_verification_engine():
    """Test verification engine."""
    from verification_models import DiagramComponent, PaperArchitectureClaim
    
    # Create test data
    diagram_components = [
        DiagramComponent(
            label="Feature Extraction",
            normalized_label="feature extraction",
            bbox={"x": 100, "y": 100, "width": 150, "height": 50},
            ocr_confidence=0.95
        ),
        DiagramComponent(
            label="ML Classifier",
            normalized_label="ml classifier",
            bbox={"x": 300, "y": 100, "width": 150, "height": 50},
            ocr_confidence=0.92
        )
    ]
    
    paper_claim = PaperArchitectureClaim(
        claim_text="The system consists of feature extraction, preprocessing, and machine learning classifier",
        components_mentioned=["feature extraction", "preprocessing", "machine learning classifier"],
        relationships_mentioned=[],
        layers_mentioned=[]
    )
    
    engine = VerificationEngine()
    result = engine.verify(
        diagram_components=diagram_components,
        diagram_relationships=[],
        paper_claims=[paper_claim],
        document_name="test.pdf",
        diagram_page=1
    )
    
    print("Verification Result:")
    print(f"  Status: {result.overall_status.value}")
    print(f"  Confidence: {result.overall_confidence:.2f}")
    print(f"  Matched components: {len(result.matched_components)}")
    print(f"  Findings: {len(result.findings)}")
    
    for finding in result.findings:
        print(f"\n  Finding: {finding.finding_type}")
        print(f"    {finding.description}")
        print(f"    Severity: {finding.severity.value}, Confidence: {finding.confidence.value}")


if __name__ == "__main__":
    test_verification_engine()
