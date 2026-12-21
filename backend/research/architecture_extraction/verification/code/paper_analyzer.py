"""
Extract architecture claims from paper text using rule-based approach.
NO LLMs, NO VLMs - only deterministic text processing.
"""
import re
from typing import List, Dict, Optional
from verification_models import PaperArchitectureClaim


class PaperArchitectureAnalyzer:
    """Extract architecture information from paper text."""
    
    def __init__(self):
        """Initialize analyzer with extraction patterns."""
        # Patterns for finding architecture descriptions
        self.architecture_patterns = [
            r'(?:the\s+)?(?:proposed\s+)?(?:system|architecture)\s+(?:consists?\s+of|contains?|includes?)\s+(.{10,200})',
            r'(?:the\s+)?(?:main\s+)?(?:components?|modules?|layers?)\s+(?:are|include|consist\s+of)\s*:?\s*(.{10,200})',
            r'(?:comprises?|composed\s+of)\s+(.{10,100})\s+(?:components?|modules?|layers?)',
        ]
        
        # Patterns for finding relationships/flows
        self.flow_patterns = [
            r'(\w+(?:\s+\w+){0,3})\s+(?:sends?|passes?|feeds?|provides?|transmits?)\s+(?:data|information|signals?|inputs?|outputs?)\s+(?:to|into)\s+(\w+(?:\s+\w+){0,3})',
            r'(\w+(?:\s+\w+){0,3})\s*(?:→|->|-->|⟶|⇒)\s*(\w+(?:\s+\w+){0,3})',
            r'(?:data|information|flow)\s+(?:from|starts\s+from)\s+(\w+(?:\s+\w+){0,3})\s+to\s+(\w+(?:\s+\w+){0,3})',
        ]
        
        # Common component keywords
        self.component_keywords = [
            'module', 'component', 'layer', 'service', 'system', 'engine',
            'processor', 'classifier', 'detector', 'extractor', 'analyzer',
            'database', 'server', 'client', 'interface', 'controller',
            'model', 'algorithm', 'network', 'sensor', 'device'
        ]
    
    def extract_claims(
        self,
        paper_text: str,
        diagram_page: Optional[int] = None
    ) -> List[PaperArchitectureClaim]:
        """
        Extract architecture claims from paper text.
        
        Args:
            paper_text: Full paper text or relevant section
            diagram_page: Optional page number for context filtering
            
        Returns:
            List of architecture claims
        """
        claims = []
        
        # Split into sentences
        sentences = self._split_sentences(paper_text)
        
        # Extract architecture descriptions
        for sentence in sentences:
            # Check if sentence describes architecture
            if self._is_architecture_sentence(sentence):
                components = self._extract_components(sentence)
                relationships = self._extract_relationships(sentence)
                layers = self._extract_layers(sentence)
                
                if components or relationships or layers:
                    claim = PaperArchitectureClaim(
                        claim_text=sentence,
                        components_mentioned=components,
                        relationships_mentioned=relationships,
                        layers_mentioned=layers,
                        source_section="auto_detected"
                    )
                    claims.append(claim)
        
        return claims
    
    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences."""
        # Simple sentence splitting
        # Could be improved with NLTK/spaCy but keeping dependencies minimal
        text = text.replace('\n', ' ')
        sentences = re.split(r'[.!?]+', text)
        return [s.strip() for s in sentences if len(s.strip()) > 10]
    
    def _is_architecture_sentence(self, sentence: str) -> bool:
        """Check if sentence describes architecture."""
        sentence_lower = sentence.lower()
        
        # Check for architecture keywords
        architecture_keywords = [
            'architecture', 'system', 'framework', 'design',
            'structure', 'consists', 'comprises', 'includes',
            'module', 'component', 'layer', 'flow', 'pipeline'
        ]
        
        return any(keyword in sentence_lower for keyword in architecture_keywords)
    
    def _extract_components(self, sentence: str) -> List[str]:
        """Extract component names from sentence."""
        components = []
        
        # Try architecture patterns first
        for pattern in self.architecture_patterns:
            matches = re.finditer(pattern, sentence, re.IGNORECASE)
            for match in matches:
                content = match.group(1)
                components.extend(self._parse_component_list(content))
        
        # Also look for explicit component mentions
        component_mentions = self._find_component_mentions(sentence)
        components.extend(component_mentions)
        
        # Remove duplicates and clean
        seen = set()
        unique_components = []
        for comp in components:
            comp_clean = comp.strip().strip(',;:')
            if comp_clean and comp_clean.lower() not in seen:
                seen.add(comp_clean.lower())
                unique_components.append(comp_clean)
        
        return unique_components
    
    def _parse_component_list(self, text: str) -> List[str]:
        """Parse a list of components from text."""
        components = []
        
        # Split by common separators
        # Handle: "A, B, and C" or "A and B" or "A, B"
        parts = re.split(r',\s*(?:and\s+)?|,\s+|\s+and\s+', text)
        
        for part in parts:
            part = part.strip()
            # Filter out non-component text
            if part and len(part) < 50:  # Components shouldn't be too long
                # Check if it looks like a component name
                if any(keyword in part.lower() for keyword in self.component_keywords):
                    components.append(part)
                elif re.search(r'^[A-Z]', part):  # Starts with capital
                    components.append(part)
        
        return components
    
    def _find_component_mentions(self, sentence: str) -> List[str]:
        """Find explicit component mentions with keywords."""
        components = []
        
        # Pattern: word(s) + component keyword
        for keyword in self.component_keywords:
            pattern = r'\b(\w+(?:\s+\w+){0,2})\s+' + keyword + r'\b'
            matches = re.finditer(pattern, sentence, re.IGNORECASE)
            for match in matches:
                component = match.group(1) + ' ' + keyword
                components.append(component)
        
        return components
    
    def _extract_relationships(self, sentence: str) -> List[Dict[str, str]]:
        """Extract relationships from sentence."""
        relationships = []
        
        for pattern in self.flow_patterns:
            matches = re.finditer(pattern, sentence, re.IGNORECASE)
            for match in matches:
                source = match.group(1).strip()
                target = match.group(2).strip()
                
                # Clean up
                source = self._clean_component_name(source)
                target = self._clean_component_name(target)
                
                if source and target:
                    relationships.append({
                        "source": source,
                        "target": target
                    })
        
        return relationships
    
    def _extract_layers(self, sentence: str) -> List[str]:
        """Extract layer mentions from sentence."""
        layers = []
        
        # Pattern: word(s) + "layer"
        pattern = r'(\w+(?:\s+\w+){0,2})\s+layer'
        matches = re.finditer(pattern, sentence, re.IGNORECASE)
        
        for match in matches:
            layer = match.group(1) + ' layer'
            layers.append(layer)
        
        return layers
    
    def _clean_component_name(self, name: str) -> str:
        """Clean component name."""
        # Remove articles
        name = re.sub(r'\b(the|a|an)\b\s+', '', name, flags=re.IGNORECASE)
        
        # Remove trailing punctuation
        name = name.strip('.,;:')
        
        return name.strip()
    
    def extract_from_sections(
        self,
        paper_text: str,
        relevant_sections: List[str] = None
    ) -> List[PaperArchitectureClaim]:
        """
        Extract claims from specific paper sections.
        
        Args:
            paper_text: Full paper text
            relevant_sections: Section names to focus on (e.g., ['methodology', 'architecture'])
            
        Returns:
            List of claims
        """
        if relevant_sections is None:
            relevant_sections = [
                'architecture', 'system design', 'methodology',
                'approach', 'framework', 'implementation'
            ]
        
        # For now, just extract from full text
        # Could be enhanced to parse section headers
        return self.extract_claims(paper_text)


def test_paper_analyzer():
    """Test paper analyzer."""
    analyzer = PaperArchitectureAnalyzer()
    
    # Test cases
    test_texts = [
        "The proposed system consists of three modules: data acquisition, preprocessing, and classification.",
        "The architecture contains an IoT layer, cloud layer, and machine learning layer.",
        "Data flows from the sensor module to the preprocessing component and then to the ML model.",
        "The framework comprises a feature extraction module and a deep learning classifier.",
    ]
    
    print("Paper Architecture Analyzer Tests:\n")
    
    for text in test_texts:
        print(f"Text: {text}\n")
        claims = analyzer.extract_claims(text)
        
        for claim in claims:
            print(f"  Components: {claim.components_mentioned}")
            print(f"  Relationships: {claim.relationships_mentioned}")
            print(f"  Layers: {claim.layers_mentioned}")
            print()


if __name__ == "__main__":
    test_paper_analyzer()
