"""
Enhanced OCR extraction with multiple preprocessing strategies.
Tests different approaches to improve text detection from architecture diagrams.
"""
import sys
import os
from pathlib import Path

# Add parent directories to path
parent_dir = str(Path(__file__).parent.parent.parent)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

import cv2
import numpy as np
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass

try:
    import pytesseract
    from PIL import Image
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False


@dataclass
class OCRResult:
    """Single OCR detection result."""
    text: str
    bbox: Tuple[int, int, int, int]  # (x, y, width, height)
    confidence: float
    method: str  # Which preprocessing method produced this


class EnhancedOCR:
    """Enhanced OCR with multiple preprocessing strategies."""
    
    def __init__(self, tesseract_cmd: str = None, min_confidence: float = 30.0):
        """
        Initialize enhanced OCR.
        
        Args:
            tesseract_cmd: Path to tesseract executable
            min_confidence: Minimum confidence threshold (0-100)
        """
        if not OCR_AVAILABLE:
            raise ImportError("pytesseract required")
        
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        
        self.min_confidence = min_confidence
        
        # Verify tesseract
        try:
            version = pytesseract.get_tesseract_version()
            print(f"EnhancedOCR: Tesseract {version}")
        except Exception as e:
            raise RuntimeError(f"Tesseract not accessible: {e}")
    
    def extract_with_preprocessing(
        self,
        image: np.ndarray,
        page: int = 1
    ) -> List[OCRResult]:
        """
        Extract text using multiple preprocessing strategies.
        
        Args:
            image: Input image (RGB)
            page: Page number
            
        Returns:
            List of OCRResult objects from all methods
        """
        print(f"\n[Enhanced OCR - Page {page}]")
        
        all_results = []
        
        # Strategy 1: Original image
        results_original = self._ocr_with_strategy(
            image, "original", psm=3
        )
        all_results.extend(results_original)
        print(f"  Original: {len(results_original)} detections")
        
        # Strategy 2: Grayscale + 2x upscale
        results_gray_2x = self._ocr_with_strategy(
            image, "gray_2x_upscale", psm=3
        )
        all_results.extend(results_gray_2x)
        print(f"  Gray 2x upscale: {len(results_gray_2x)} detections")
        
        # Strategy 3: Otsu thresholding
        results_otsu = self._ocr_with_strategy(
            image, "otsu_threshold", psm=3
        )
        all_results.extend(results_otsu)
        print(f"  Otsu threshold: {len(results_otsu)} detections")
        
        # Strategy 4: Adaptive thresholding
        results_adaptive = self._ocr_with_strategy(
            image, "adaptive_threshold", psm=3
        )
        all_results.extend(results_adaptive)
        print(f"  Adaptive threshold: {len(results_adaptive)} detections")
        
        # Strategy 5: CLAHE (Contrast Limited Adaptive Histogram Equalization)
        results_clahe = self._ocr_with_strategy(
            image, "clahe", psm=3
        )
        all_results.extend(results_clahe)
        print(f"  CLAHE: {len(results_clahe)} detections")
        
        # Strategy 6: PSM 11 (sparse text) on grayscale
        results_sparse = self._ocr_with_strategy(
            image, "gray_sparse", psm=11
        )
        all_results.extend(results_sparse)
        print(f"  Sparse text (PSM 11): {len(results_sparse)} detections")
        
        # Deduplicate and merge
        merged_results = self._merge_detections(all_results)
        print(f"  Total after merge: {len(merged_results)} unique detections")
        
        return merged_results
    
    def _ocr_with_strategy(
        self,
        image: np.ndarray,
        strategy: str,
        psm: int = 3
    ) -> List[OCRResult]:
        """
        Run OCR with specific preprocessing strategy.
        
        Args:
            image: Input image (RGB)
            strategy: Preprocessing strategy name
            psm: Tesseract PSM mode
            
        Returns:
            List of OCR results
        """
        # Preprocess based on strategy
        processed = self._preprocess(image, strategy)
        
        # Convert to PIL Image
        pil_img = Image.fromarray(processed)
        
        # Run Tesseract with specified PSM
        config = f'--psm {psm} --oem 3'
        
        try:
            data = pytesseract.image_to_data(
                pil_img,
                config=config,
                output_type=pytesseract.Output.DICT
            )
        except Exception as e:
            print(f"    OCR error with {strategy}: {e}")
            return []
        
        # Parse results
        results = []
        n_boxes = len(data['text'])
        
        for i in range(n_boxes):
            text = data['text'][i].strip()
            conf = float(data['conf'][i])
            
            if not text or conf < self.min_confidence:
                continue
            
            x = data['left'][i]
            y = data['top'][i]
            w = data['width'][i]
            h = data['height'][i]
            
            # Adjust coordinates if image was scaled
            if '2x' in strategy:
                x, y, w, h = x // 2, y // 2, w // 2, h // 2
            elif '3x' in strategy:
                x, y, w, h = x // 3, y // 3, w // 3, h // 3
            
            result = OCRResult(
                text=text,
                bbox=(x, y, w, h),
                confidence=conf / 100.0,  # Normalize to 0-1
                method=strategy
            )
            results.append(result)
        
        return results
    
    def _preprocess(self, image: np.ndarray, strategy: str) -> np.ndarray:
        """
        Apply preprocessing strategy to image.
        
        Args:
            image: Input image (RGB)
            strategy: Strategy name
            
        Returns:
            Preprocessed image
        """
        if strategy == "original":
            return image
        
        # Convert to grayscale
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        
        if strategy == "gray_2x_upscale":
            # 2x upscaling
            h, w = gray.shape
            upscaled = cv2.resize(gray, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)
            return cv2.cvtColor(upscaled, cv2.COLOR_GRAY2RGB)
        
        elif strategy == "gray_3x_upscale":
            # 3x upscaling
            h, w = gray.shape
            upscaled = cv2.resize(gray, (w * 3, h * 3), interpolation=cv2.INTER_CUBIC)
            return cv2.cvtColor(upscaled, cv2.COLOR_GRAY2RGB)
        
        elif strategy == "otsu_threshold":
            # Otsu's binarization
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            return cv2.cvtColor(binary, cv2.COLOR_GRAY2RGB)
        
        elif strategy == "adaptive_threshold":
            # Adaptive thresholding
            binary = cv2.adaptiveThreshold(
                gray, 255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                blockSize=11,
                C=2
            )
            return cv2.cvtColor(binary, cv2.COLOR_GRAY2RGB)
        
        elif strategy == "clahe":
            # Contrast Limited Adaptive Histogram Equalization
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(gray)
            return cv2.cvtColor(enhanced, cv2.COLOR_GRAY2RGB)
        
        elif strategy == "gray_sparse":
            # Just grayscale for sparse text mode
            return cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
        
        else:
            # Default: return grayscale as RGB
            return cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
    
    def _merge_detections(self, all_results: List[OCRResult]) -> List[OCRResult]:
        """
        Merge detections from different strategies.
        Keep highest confidence for overlapping detections.
        
        Args:
            all_results: All OCR results from different strategies
            
        Returns:
            Merged list of unique detections
        """
        if not all_results:
            return []
        
        # Group by text content (case-insensitive)
        text_groups = {}
        for result in all_results:
            key = result.text.lower()
            if key not in text_groups:
                text_groups[key] = []
            text_groups[key].append(result)
        
        # For each text, keep highest confidence detection
        merged = []
        for text_key, results in text_groups.items():
            # Sort by confidence descending
            results.sort(key=lambda r: r.confidence, reverse=True)
            best = results[0]
            
            # If multiple high-confidence detections, check spatial overlap
            if len(results) > 1:
                # Keep the one with best confidence and reasonable bbox
                for r in results:
                    if r.bbox[2] > 0 and r.bbox[3] > 0:  # Valid bbox
                        best = r
                        break
            
            merged.append(best)
        
        return merged


def test_enhanced_ocr():
    """Test enhanced OCR on a sample diagram."""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python ocr_enhanced.py <image_path>")
        sys.exit(1)
    
    image_path = sys.argv[1]
    
    # Load image
    from PIL import Image as PILImage
    pil_img = PILImage.open(image_path)
    if pil_img.mode != 'RGB':
        pil_img = pil_img.convert('RGB')
    img_array = np.array(pil_img)
    
    # Test enhanced OCR
    ocr = EnhancedOCR(tesseract_cmd=r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    results = ocr.extract_with_preprocessing(img_array)
    
    print(f"\n=== Enhanced OCR Results ===")
    print(f"Total detections: {len(results)}")
    
    # Group by method
    by_method = {}
    for r in results:
        if r.method not in by_method:
            by_method[r.method] = []
        by_method[r.method].append(r)
    
    for method, results_list in by_method.items():
        print(f"\n{method}:")
        for r in results_list:
            print(f"  '{r.text}' (conf: {r.confidence:.2f}, bbox: {r.bbox})")


if __name__ == "__main__":
    test_enhanced_ocr()
