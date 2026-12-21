"""
Enhanced OCR Service for Architecture Diagram Extraction — Agent 2.

Refactored from Experiment 3 research implementation.
Provides multi-strategy OCR to maximize text extraction from diagrams.

Key improvements over baseline:
- 6 preprocessing strategies (original, gray_2x_upscale, otsu_threshold, 
  adaptive_threshold, CLAHE, sparse_text_PSM11)
- Intelligent result merging to avoid duplicates
- Achieved 200% improvement in label detection in research testing

Design decisions:
- Reuses proven multi-strategy approach from Experiment 3
- Returns structured OCRResult with confidence scores
- Gracefully handles missing dependencies (pytesseract)
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# Optional dependencies - architecture extraction requires pytesseract + tesseract binary
try:
    import pytesseract
    from PIL import Image
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    logger.warning("pytesseract not available - architecture OCR will be disabled")


@dataclass
class OCRResult:
    """Single OCR detection result with bounding box and confidence."""
    text: str
    bbox: tuple[int, int, int, int]  # (x, y, width, height)
    confidence: float  # 0-100
    method: str  # Which preprocessing method produced this


class ArchitectureOCRError(Exception):
    """Raised when OCR extraction fails."""


class ArchitectureOCR:
    """
    Enhanced OCR extraction using multiple preprocessing strategies.
    
    Usage:
        ocr = ArchitectureOCR(tesseract_cmd="/path/to/tesseract")
        results = ocr.extract_text(diagram_image, page=1)
    """
    
    def __init__(
        self,
        tesseract_cmd: Optional[str] = None,
        min_confidence: float = 30.0
    ):
        """
        Initialize architecture OCR service.
        
        Args:
            tesseract_cmd: Path to tesseract executable (None = use system default)
            min_confidence: Minimum confidence threshold (0-100)
            
        Raises:
            ArchitectureOCRError: If pytesseract not available or tesseract not accessible
        """
        if not OCR_AVAILABLE:
            raise ArchitectureOCRError(
                "pytesseract is required for architecture diagram extraction. "
                "Install with: pip install pytesseract"
            )
        
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        
        self.min_confidence = min_confidence
        
        # Verify tesseract accessibility
        try:
            version = pytesseract.get_tesseract_version()
            logger.info(f"ArchitectureOCR initialized with Tesseract {version}")
        except Exception as exc:
            raise ArchitectureOCRError(
                f"Tesseract binary not accessible: {exc}. "
                "Ensure tesseract-ocr is installed on your system."
            ) from exc
    
    def extract_text(
        self,
        image: np.ndarray,
        page: int = 1
    ) -> list[OCRResult]:
        """
        Extract text using multiple preprocessing strategies.
        
        This uses 6 different preprocessing approaches and merges results
        to maximize text detection from architecture diagrams.
        
        Args:
            image: Input image (RGB numpy array)
            page: Page number for logging
            
        Returns:
            List of OCRResult objects (deduplicated and merged)
        """
        logger.info(f"Starting enhanced OCR extraction (page {page})")
        
        all_results: list[OCRResult] = []
        
        # Strategy 1: Original image
        results_original = self._ocr_with_strategy(image, "original", psm=3)
        all_results.extend(results_original)
        logger.debug(f"  Original: {len(results_original)} detections")
        
        # Strategy 2: Grayscale + 2x upscale
        results_gray_2x = self._ocr_with_strategy(image, "gray_2x_upscale", psm=3)
        all_results.extend(results_gray_2x)
        logger.debug(f"  Gray 2x upscale: {len(results_gray_2x)} detections")
        
        # Strategy 3: Otsu thresholding
        results_otsu = self._ocr_with_strategy(image, "otsu_threshold", psm=3)
        all_results.extend(results_otsu)
        logger.debug(f"  Otsu threshold: {len(results_otsu)} detections")
        
        # Strategy 4: Adaptive thresholding
        results_adaptive = self._ocr_with_strategy(image, "adaptive_threshold", psm=3)
        all_results.extend(results_adaptive)
        logger.debug(f"  Adaptive threshold: {len(results_adaptive)} detections")
        
        # Strategy 5: CLAHE (Contrast Limited Adaptive Histogram Equalization)
        results_clahe = self._ocr_with_strategy(image, "clahe", psm=3)
        all_results.extend(results_clahe)
        logger.debug(f"  CLAHE: {len(results_clahe)} detections")
        
        # Strategy 6: PSM 11 (sparse text) on grayscale
        results_sparse = self._ocr_with_strategy(image, "gray_sparse", psm=11)
        all_results.extend(results_sparse)
        logger.debug(f"  Sparse text (PSM 11): {len(results_sparse)} detections")
        
        # Deduplicate and merge
        merged_results = self._merge_detections(all_results)
        logger.info(f"Enhanced OCR complete: {len(merged_results)} unique detections")
        
        return merged_results
    
    def _ocr_with_strategy(
        self,
        image: np.ndarray,
        strategy: str,
        psm: int = 3
    ) -> list[OCRResult]:
        """
        Run OCR with specific preprocessing strategy.
        
        Args:
            image: Input image (RGB)
            strategy: Preprocessing strategy name
            psm: Tesseract PSM (Page Segmentation Mode)
                 3 = Fully automatic page segmentation
                 11 = Sparse text (find as much text as possible)
                 
        Returns:
            List of OCR results from this strategy
        """
        try:
            # Preprocess based on strategy
            processed = self._preprocess(image, strategy)
            
            # Convert to PIL Image
            pil_img = Image.fromarray(processed)
            
            # Run tesseract with bounding box data
            custom_config = f"--psm {psm}"
            data = pytesseract.image_to_data(
                pil_img,
                config=custom_config,
                output_type=pytesseract.Output.DICT
            )
            
            # Parse results
            results: list[OCRResult] = []
            n_boxes = len(data['text'])
            
            for i in range(n_boxes):
                text = data['text'][i].strip()
                conf = float(data['conf'][i])
                
                # Filter low-quality detections
                if conf < self.min_confidence or not text:
                    continue
                
                x, y, w, h = data['left'][i], data['top'][i], data['width'][i], data['height'][i]
                
                results.append(OCRResult(
                    text=text,
                    bbox=(x, y, w, h),
                    confidence=conf,
                    method=strategy
                ))
            
            return results
            
        except Exception as exc:
            logger.warning(f"OCR strategy '{strategy}' failed: {exc}")
            return []
    
    def _preprocess(self, image: np.ndarray, strategy: str) -> np.ndarray:
        """
        Apply preprocessing strategy to image.
        
        Args:
            image: Input image (RGB)
            strategy: Strategy name
            
        Returns:
            Preprocessed image (grayscale or RGB)
        """
        if strategy == "original":
            return image
        
        elif strategy == "gray_2x_upscale":
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            upscaled = cv2.resize(
                gray,
                None,
                fx=2.0,
                fy=2.0,
                interpolation=cv2.INTER_CUBIC
            )
            return upscaled
        
        elif strategy == "otsu_threshold":
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            return binary
        
        elif strategy == "adaptive_threshold":
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            binary = cv2.adaptiveThreshold(
                gray,
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                blockSize=11,
                C=2
            )
            return binary
        
        elif strategy == "clahe":
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(gray)
            return enhanced
        
        elif strategy == "gray_sparse":
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            return gray
        
        else:
            logger.warning(f"Unknown strategy '{strategy}', using original")
            return image
    
    def _merge_detections(self, all_results: list[OCRResult]) -> list[OCRResult]:
        """
        Merge detections from multiple strategies, removing duplicates.
        
        Two detections are considered duplicates if their bounding boxes
        overlap significantly (IoU > 0.5) and text is similar.
        
        When duplicates found, keeps the one with highest confidence.
        
        Args:
            all_results: All OCR results from all strategies
            
        Returns:
            Deduplicated list of results
        """
        if not all_results:
            return []
        
        # Sort by confidence (descending) so we keep high-confidence detections
        sorted_results = sorted(all_results, key=lambda r: r.confidence, reverse=True)
        
        merged: list[OCRResult] = []
        
        for result in sorted_results:
            # Check if similar detection already exists
            is_duplicate = False
            
            for existing in merged:
                # Check bbox overlap (IoU)
                iou = self._calculate_iou(result.bbox, existing.bbox)
                
                # Check text similarity (case-insensitive)
                text_similar = (
                    result.text.lower() == existing.text.lower() or
                    result.text.lower() in existing.text.lower() or
                    existing.text.lower() in result.text.lower()
                )
                
                if iou > 0.5 and text_similar:
                    is_duplicate = True
                    break
            
            if not is_duplicate:
                merged.append(result)
        
        return merged
    
    def _calculate_iou(
        self,
        bbox1: tuple[int, int, int, int],
        bbox2: tuple[int, int, int, int]
    ) -> float:
        """
        Calculate Intersection over Union (IoU) for two bounding boxes.
        
        Args:
            bbox1, bbox2: (x, y, width, height)
            
        Returns:
            IoU score (0.0 to 1.0)
        """
        x1, y1, w1, h1 = bbox1
        x2, y2, w2, h2 = bbox2
        
        # Convert to (x1, y1, x2, y2) format
        box1 = (x1, y1, x1 + w1, y1 + h1)
        box2 = (x2, y2, x2 + w2, y2 + h2)
        
        # Calculate intersection
        x_left = max(box1[0], box2[0])
        y_top = max(box1[1], box2[1])
        x_right = min(box1[2], box2[2])
        y_bottom = min(box1[3], box2[3])
        
        if x_right < x_left or y_bottom < y_top:
            return 0.0
        
        intersection = (x_right - x_left) * (y_bottom - y_top)
        
        # Calculate union
        area1 = w1 * h1
        area2 = w2 * h2
        union = area1 + area2 - intersection
        
        if union == 0:
            return 0.0
        
        return intersection / union
