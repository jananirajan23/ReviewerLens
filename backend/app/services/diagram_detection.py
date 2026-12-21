"""
Diagram Detection Service — Agent 2.

Identifies and extracts architecture/system diagram candidates from PDF pages.
Uses figure detection, caption analysis, and textual context to classify diagrams.

Key capabilities:
- Multi-diagram support (detects all architecture diagrams in a PDF)
- Figure caption extraction and analysis
- Architecture-specific keyword detection
- Confidence scoring for each candidate
- Distinguishes architecture diagrams from other figures (charts, photos, etc.)
"""
from __future__ import annotations

import base64
import io
import logging
import re
from typing import Optional

import cv2
import fitz  # PyMuPDF
import numpy as np
from PIL import Image

from app.schemas.architecture import DiagramCandidate, DiagramDetectionStatus
from app.schemas.document import ExtractedDocument

logger = logging.getLogger(__name__)


# Keywords that suggest architecture/system diagrams
ARCHITECTURE_KEYWORDS = [
    "architecture", "system", "component", "module", "layer",
    "framework", "structure", "design", "pipeline", "workflow",
    "infrastructure", "topology", "deployment", "service",
    "database", "api", "server", "client", "backend", "frontend",
    "microservice", "flow", "diagram", "overview"
]

# Keywords that suggest non-architecture figures
EXCLUSION_KEYWORDS = [
    "graph", "chart", "plot", "histogram", "scatter",
    "bar chart", "pie chart", "line graph", "table",
    "screenshot", "photo", "image", "result", "performance",
    "accuracy", "comparison", "evaluation"
]


class DiagramDetectionError(Exception):
    """Raised when diagram detection fails."""


class DiagramDetector:
    """
    Detect and extract architecture diagram candidates from PDFs.
    
    Workflow:
    1. Iterate through PDF pages
    2. Detect figure regions (images, drawings)
    3. Extract captions and surrounding text
    4. Classify as architecture diagram or other
    5. Return list of DiagramCandidate objects
    
    Usage:
        detector = DiagramDetector()
        candidates = detector.detect_diagrams(document, pdf_bytes)
    """
    
    def __init__(
        self,
        min_diagram_area: int = 5000,  # Minimum area in pixels²
        max_diagram_ratio: float = 0.8  # Maximum page coverage ratio
    ):
        """
        Initialize diagram detector.
        
        Args:
            min_diagram_area: Minimum diagram area to consider
            max_diagram_ratio: Maximum ratio of page area (to exclude full-page images)
        """
        self.min_diagram_area = min_diagram_area
        self.max_diagram_ratio = max_diagram_ratio
    
    def detect_diagrams(
        self,
        document: ExtractedDocument,
        pdf_bytes: bytes
    ) -> list[DiagramCandidate]:
        """
        Detect all architecture diagram candidates in a PDF.
        
        Args:
            document: Extracted document with text content
            pdf_bytes: Raw PDF bytes for image extraction
            
        Returns:
            List of DiagramCandidate objects (may be empty)
        """
        logger.info(f"Starting diagram detection for {document.filename}")
        
        candidates: list[DiagramCandidate] = []
        
        try:
            pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            
            for page_num in range(len(pdf_doc)):
                page = pdf_doc.load_page(page_num)
                page_number = page_num + 1  # 1-indexed
                
                # Get page text for context
                page_text = document.pages[page_num].text if page_num < len(document.pages) else ""
                
                # Detect figures on this page
                page_candidates = self._detect_page_diagrams(
                    page,
                    page_number,
                    page_text
                )
                
                candidates.extend(page_candidates)
            
            pdf_doc.close()
            
            logger.info(f"Detected {len(candidates)} diagram candidates")
            
            # Filter and rank candidates
            candidates = self._filter_and_rank_candidates(candidates)
            
            return candidates
            
        except Exception as exc:
            logger.error(f"Diagram detection failed: {exc}")
            raise DiagramDetectionError(f"Failed to detect diagrams: {exc}") from exc
    
    def _detect_page_diagrams(
        self,
        page: fitz.Page,
        page_number: int,
        page_text: str
    ) -> list[DiagramCandidate]:
        """
        Detect diagram candidates on a single PDF page.
        
        Args:
            page: PyMuPDF page object
            page_number: Page number (1-indexed)
            page_text: Extracted text from this page
            
        Returns:
            List of candidates found on this page
        """
        candidates: list[DiagramCandidate] = []
        
        # Strategy 1: Extract embedded images
        image_list = page.get_images(full=True)
        
        for img_index, img_info in enumerate(image_list):
            try:
                # Extract image
                xref = img_info[0]
                base_image = page.parent.extract_image(xref)
                image_bytes = base_image["image"]
                
                # Load as PIL Image to get dimensions
                pil_img = Image.open(io.BytesIO(image_bytes))
                width, height = pil_img.size
                area = width * height
                
                # Filter by size
                if area < self.min_diagram_area:
                    continue
                
                # Get image position on page
                img_rects = page.get_image_rects(xref)
                if not img_rects:
                    continue
                
                img_rect = img_rects[0]  # First occurrence
                
                # Calculate page coverage ratio
                page_area = page.rect.width * page.rect.height
                img_page_area = img_rect.width * img_rect.height
                coverage_ratio = img_page_area / page_area if page_area > 0 else 0
                
                # Skip full-page images (likely not diagrams)
                if coverage_ratio > self.max_diagram_ratio:
                    continue
                
                # Extract caption and context
                caption = self._extract_caption_near_image(page_text, img_rect, page)
                context = self._extract_context_near_image(page_text, img_rect, page)
                
                # Classify as architecture diagram
                detection_result = self._classify_diagram(
                    caption=caption,
                    context=context,
                    image_area=area
                )
                
                # Create candidate
                diagram_id = f"page{page_number}_img{img_index + 1}"
                
                candidate = DiagramCandidate(
                    diagram_id=diagram_id,
                    page=page_number,
                    detection_status=detection_result["status"],
                    confidence=detection_result["confidence"],
                    caption=caption,
                    context=context,
                    detection_notes=detection_result["notes"]
                )
                
                candidates.append(candidate)
                
                logger.debug(
                    f"Found candidate {diagram_id}: "
                    f"{detection_result['status'].value} "
                    f"(confidence: {detection_result['confidence']:.2f})"
                )
                
            except Exception as exc:
                logger.warning(f"Failed to process image {img_index} on page {page_number}: {exc}")
                continue
        
        return candidates
    
    def _extract_caption_near_image(
        self,
        page_text: str,
        img_rect: fitz.Rect,
        page: fitz.Page
    ) -> Optional[str]:
        """
        Extract figure caption near an image.
        
        Looks for patterns like:
        - "Figure 1: System Architecture"
        - "Fig. 2. Component Diagram"
        - "Architecture Overview"
        
        Args:
            page_text: Full page text
            img_rect: Image rectangle
            page: PyMuPDF page
            
        Returns:
            Caption string or None
        """
        # Common figure caption patterns
        caption_patterns = [
            r'(?:Figure|Fig\.?)\s+\d+[\.:]\s*([^\n]+)',
            r'(?:Diagram|Architecture|System)\s*\d*[\.:]\s*([^\n]+)',
        ]
        
        # Search in text near image (rough heuristic)
        lines = page_text.split('\n')
        
        for pattern in caption_patterns:
            matches = re.finditer(pattern, page_text, re.IGNORECASE)
            for match in matches:
                # If we find a figure caption, return it
                caption_text = match.group(0).strip()
                if len(caption_text) > 5 and len(caption_text) < 200:
                    return caption_text
        
        return None
    
    def _extract_context_near_image(
        self,
        page_text: str,
        img_rect: fitz.Rect,
        page: fitz.Page
    ) -> Optional[str]:
        """
        Extract surrounding textual context near an image.
        
        Returns a snippet of text that appears near the image,
        which may contain architecture-related terms.
        
        Args:
            page_text: Full page text
            img_rect: Image rectangle
            page: PyMuPDF page
            
        Returns:
            Context string or None
        """
        # For simplicity, return a segment of page text
        # In a more sophisticated version, we'd extract text blocks near the image bbox
        
        if not page_text or len(page_text) < 50:
            return None
        
        # Return a representative portion (first 500 chars)
        context = page_text[:500].strip()
        
        return context if context else None
    
    def _classify_diagram(
        self,
        caption: Optional[str],
        context: Optional[str],
        image_area: int
    ) -> dict[str, any]:
        """
        Classify whether a figure is an architecture diagram.
        
        Classification logic:
        1. Check caption for architecture keywords
        2. Check context for architecture keywords
        3. Check for exclusion keywords (charts, graphs, etc.)
        4. Calculate confidence score
        
        Args:
            caption: Figure caption
            context: Surrounding text context
            image_area: Image area in pixels²
            
        Returns:
            Dict with "status" (DiagramDetectionStatus), "confidence" (float), "notes" (list)
        """
        confidence = 0.5  # Base confidence
        notes = []
        
        # Combine caption and context for analysis
        text_to_analyze = ""
        if caption:
            text_to_analyze += caption.lower() + " "
        if context:
            text_to_analyze += context.lower()
        
        if not text_to_analyze:
            # No text available - uncertain
            return {
                "status": DiagramDetectionStatus.UNCERTAIN,
                "confidence": 0.3,
                "notes": ["No caption or context text available for classification"]
            }
        
        # Count architecture keywords
        arch_keyword_count = sum(
            1 for keyword in ARCHITECTURE_KEYWORDS
            if keyword in text_to_analyze
        )
        
        # Count exclusion keywords
        excl_keyword_count = sum(
            1 for keyword in EXCLUSION_KEYWORDS
            if keyword in text_to_analyze
        )
        
        # Classification logic
        if arch_keyword_count >= 2:
            # Multiple architecture keywords - likely architecture diagram
            confidence = min(0.7 + (arch_keyword_count * 0.05), 0.95)
            status = DiagramDetectionStatus.ARCHITECTURE
            notes.append(f"Found {arch_keyword_count} architecture-related keywords")
        elif arch_keyword_count == 1:
            # Single architecture keyword - possibly architecture diagram
            confidence = 0.6
            status = DiagramDetectionStatus.ARCHITECTURE
            notes.append("Found architecture-related keyword")
        elif excl_keyword_count > 0:
            # Exclusion keywords present - likely not architecture diagram
            confidence = 0.3
            status = DiagramDetectionStatus.UNCERTAIN
            notes.append(f"Found {excl_keyword_count} exclusion keywords suggesting non-architecture figure")
        else:
            # No clear signals - uncertain
            confidence = 0.4
            status = DiagramDetectionStatus.UNCERTAIN
            notes.append("Insufficient textual evidence for confident classification")
        
        # Adjust confidence based on image size
        # Very small or very large images are less likely to be architecture diagrams
        if image_area < 10000:
            confidence *= 0.8
            notes.append("Small image size reduces confidence")
        elif image_area > 2000000:
            confidence *= 0.9
            notes.append("Very large image reduces confidence")
        
        return {
            "status": status,
            "confidence": round(confidence, 2),
            "notes": notes
        }
    
    def _filter_and_rank_candidates(
        self,
        candidates: list[DiagramCandidate]
    ) -> list[DiagramCandidate]:
        """
        Filter and rank diagram candidates.
        
        Removes very low-confidence candidates and sorts by confidence.
        
        Args:
            candidates: All detected candidates
            
        Returns:
            Filtered and sorted candidates
        """
        # Filter: Keep only candidates with confidence >= 0.3
        filtered = [c for c in candidates if c.confidence >= 0.3]
        
        # Sort by confidence (descending), then by page number
        filtered.sort(key=lambda c: (-c.confidence, c.page))
        
        logger.info(
            f"Filtered {len(candidates)} candidates to {len(filtered)} "
            f"(removed {len(candidates) - len(filtered)} low-confidence)"
        )
        
        return filtered
    
    def extract_diagram_image(
        self,
        pdf_bytes: bytes,
        candidate: DiagramCandidate
    ) -> Optional[np.ndarray]:
        """
        Extract diagram image as numpy array for processing.
        
        Args:
            pdf_bytes: Raw PDF bytes
            candidate: Diagram candidate to extract
            
        Returns:
            RGB numpy array or None if extraction fails
        """
        try:
            pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            page = pdf_doc.load_page(candidate.page - 1)  # 0-indexed
            
            # Extract first image on this page
            # (In future, could use candidate.diagram_id to extract specific image)
            image_list = page.get_images(full=True)
            
            if not image_list:
                logger.warning(f"No images found on page {candidate.page}")
                pdf_doc.close()
                return None
            
            # Extract first image (simplified - should match diagram_id logic)
            xref = image_list[0][0]
            base_image = page.parent.extract_image(xref)
            image_bytes = base_image["image"]
            
            # Convert to RGB numpy array
            pil_img = Image.open(io.BytesIO(image_bytes))
            
            # Convert to RGB if necessary
            if pil_img.mode != 'RGB':
                pil_img = pil_img.convert('RGB')
            
            img_array = np.array(pil_img)
            
            pdf_doc.close()
            
            return img_array
            
        except Exception as exc:
            logger.error(f"Failed to extract diagram image: {exc}")
            return None
    
    def diagram_to_base64_png(self, image: np.ndarray) -> str:
        """
        Convert diagram image to base64-encoded PNG for frontend display.
        
        Args:
            image: RGB numpy array
            
        Returns:
            Base64-encoded PNG string
        """
        # Convert numpy array to PIL Image
        pil_img = Image.fromarray(image.astype('uint8'))
        
        # Save to bytes buffer as PNG
        buffer = io.BytesIO()
        pil_img.save(buffer, format='PNG')
        buffer.seek(0)
        
        # Encode as base64
        img_base64 = base64.b64encode(buffer.read()).decode('utf-8')
        
        return img_base64
