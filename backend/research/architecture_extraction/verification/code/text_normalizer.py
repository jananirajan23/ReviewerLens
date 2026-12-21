"""
Text normalization for component matching.
Handles naming variations without semantic inference.
"""
import re
from typing import Tuple, Optional


class TextNormalizer:
    """Normalize text for component matching."""
    
    def __init__(self):
        """Initialize normalizer with known abbreviations."""
        # Common abbreviations in architecture diagrams
        self.abbreviations = {
            "ml": "machine learning",
            "ai": "artificial intelligence",
            "db": "database",
            "api": "application programming interface",
            "ui": "user interface",
            "iot": "internet of things",
            "http": "hypertext transfer protocol",
            "rest": "representational state transfer",
            "sql": "structured query language",
            "nosql": "not only sql",
            "cpu": "central processing unit",
            "gpu": "graphics processing unit",
            "ram": "random access memory",
            "os": "operating system",
            "vm": "virtual machine",
            "aws": "amazon web services",
            "gcp": "google cloud platform",
            "cdn": "content delivery network",
            "dns": "domain name system",
            "vpn": "virtual private network",
            "ssl": "secure sockets layer",
            "tls": "transport layer security",
            "tcp": "transmission control protocol",
            "udp": "user datagram protocol",
            "ip": "internet protocol",
            "lan": "local area network",
            "wan": "wide area network",
            "nas": "network attached storage",
            "san": "storage area network"
        }
    
    def normalize(self, text: str) -> str:
        """
        Normalize text for matching.
        
        Args:
            text: Original text
            
        Returns:
            Normalized text
        """
        if not text:
            return ""
        
        # Lowercase
        normalized = text.lower()
        
        # Remove extra whitespace
        normalized = " ".join(normalized.split())
        
        # Remove common punctuation (but keep hyphens in words)
        normalized = re.sub(r'[,\.!?;:()\[\]{}"\']', '', normalized)
        
        # Remove "module", "layer", "component", "service" suffixes
        # These are often added inconsistently
        for suffix in [" module", " layer", " component", " service", " system"]:
            if normalized.endswith(suffix):
                normalized = normalized[:-len(suffix)].strip()
        
        return normalized
    
    def expand_abbreviations(self, text: str) -> str:
        """
        Expand known abbreviations.
        
        Args:
            text: Text with potential abbreviations
            
        Returns:
            Text with abbreviations expanded
        """
        normalized = text.lower()
        
        # Expand word-level abbreviations
        words = normalized.split()
        expanded_words = []
        
        for word in words:
            # Remove punctuation for matching
            clean_word = re.sub(r'[^\w]', '', word)
            if clean_word in self.abbreviations:
                expanded_words.append(self.abbreviations[clean_word])
            else:
                expanded_words.append(word)
        
        return " ".join(expanded_words)
    
    def calculate_similarity(self, text1: str, text2: str) -> Tuple[float, str]:
        """
        Calculate similarity between two texts.
        
        Returns:
            Tuple of (similarity_score, match_method)
            
        Match methods:
            - "exact": Perfect match
            - "normalized": Match after normalization
            - "abbreviation": Match after abbreviation expansion
            - "partial": Partial token overlap
            - "none": No match
        """
        if not text1 or not text2:
            return 0.0, "none"
        
        # Exact match
        if text1 == text2:
            return 1.0, "exact"
        
        # Normalized match
        norm1 = self.normalize(text1)
        norm2 = self.normalize(text2)
        
        if norm1 == norm2:
            return 0.95, "normalized"
        
        # Abbreviation expansion match
        exp1 = self.expand_abbreviations(norm1)
        exp2 = self.expand_abbreviations(norm2)
        
        if exp1 == exp2:
            return 0.90, "abbreviation"
        
        # Token overlap (partial matching)
        tokens1 = set(norm1.split())
        tokens2 = set(norm2.split())
        
        if not tokens1 or not tokens2:
            return 0.0, "none"
        
        # Jaccard similarity
        intersection = tokens1 & tokens2
        union = tokens1 | tokens2
        
        if union:
            jaccard = len(intersection) / len(union)
            
            # Require significant overlap for partial match
            if jaccard >= 0.5:
                return jaccard * 0.80, "partial"  # Scale down partial matches
        
        # Check if one is substring of other (after normalization)
        if norm1 in norm2 or norm2 in norm1:
            # Calculate coverage
            shorter = min(len(norm1), len(norm2))
            longer = max(len(norm1), len(norm2))
            coverage = shorter / longer
            
            if coverage >= 0.7:
                return coverage * 0.75, "partial"
        
        return 0.0, "none"
    
    def find_best_match(
        self,
        target: str,
        candidates: list,
        threshold: float = 0.7
    ) -> Optional[Tuple[str, float, str]]:
        """
        Find best matching candidate for target.
        
        Args:
            target: Target text to match
            candidates: List of candidate texts
            threshold: Minimum similarity threshold
            
        Returns:
            Tuple of (best_match, similarity, method) or None
        """
        best_match = None
        best_similarity = 0.0
        best_method = "none"
        
        for candidate in candidates:
            similarity, method = self.calculate_similarity(target, candidate)
            
            if similarity > best_similarity and similarity >= threshold:
                best_similarity = similarity
                best_match = candidate
                best_method = method
        
        if best_match:
            return (best_match, best_similarity, best_method)
        
        return None


def test_text_normalizer():
    """Test text normalizer."""
    normalizer = TextNormalizer()
    
    # Test cases
    test_cases = [
        ("Machine Learning Module", "ml module"),
        ("Database", "DB"),
        ("User Interface Layer", "ui"),
        ("preprocessing", "Preprocessing Module"),
        ("Feature Extraction", "feature extraction component"),
        ("IoT Sensors", "Internet of Things sensors"),
    ]
    
    print("Text Normalization Tests:\n")
    
    for text1, text2 in test_cases:
        similarity, method = normalizer.calculate_similarity(text1, text2)
        print(f"'{text1}' vs '{text2}'")
        print(f"  Similarity: {similarity:.2f}, Method: {method}")
        print(f"  Normalized: '{normalizer.normalize(text1)}' vs '{normalizer.normalize(text2)}'")
        print()


if __name__ == "__main__":
    test_text_normalizer()
