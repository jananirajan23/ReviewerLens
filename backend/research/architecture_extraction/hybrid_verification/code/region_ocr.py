"""
Region-based OCR extraction.
Extracts text from individual bounded regions (component boxes).
"""
import sys
import os
from pathlib import Path

parent_dir = str(Path(__file__).parent.parent.parent)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

import cv2
import numpy as np
from typing import List, Tuple, Optional

# Import from baseline
from models import VisualShape

from ocr_enhanced import OCRResult, EnhancedOCR


class RegionOCR:
    """Extract text from specific regions in the image."""
    
    def __init__(self, tesseract_cmd: str = None, padding: int = 5):
        """
        Initialize region-based OCR.
        
        Args:
            tesseract_cmd: Path to tesseract
            padding: Pixels to add around regions
        """
        self.ocr = EnhancedOCR(tesseract_cmd=tesseract_cmd, min_confidence=30.0)
        self.padding = padding
    
    def extract_from_regions(
        self,
        image: np.ndarray,
        shapes: List[VisualShape]
    ) -> List[OCRResult]:
        """
        Extract text from bounded regions (shapes).
        
        Args:
            image: Full image (RGB)
            shapes: List of detected shapes
            
        Returns:
            List of OCR results with adjusted coordinates
        """
        print(f"\n[Region-Based OCR]")
        print(f"  Processing {len(shapes)} regions")
        
        all_results = []
        
        for i, shape in enumerate(shapes):
            # Extract region with padding
            x1 = max(0, shape.bbox.x_min - self.padding)
            y1 = max(0, shape.bbox.y_min - self.padding)
            x2 = min(image.shape[1], shape.bbox.x_max + self.padding)
            y2 = min(image.shape[0], shape.bbox.y_max + self.padding)
            
            if x2 <= x1 or y2 <= y1:
                continue  # Invalid region
            
            region = image[y1:y2, x1:x2]
            
            if region.size == 0:
                continue
            
            # Try focused OCR on this region
            region_results = self._ocr_region(region, x1, y1, i)
            all_results.extend(region_results)
        
        print(f"  Extracted {len(all_results)} detections from regions")
        
        return all_results
    
    def _ocr_region(
        self,
        region: np.ndarray,
        offset_x: int,
        offset_y: int,
        region_id: int
    ) -> List[OCRResult]:
        """
        Run OCR on a single region.
        
        Args:
            region: Region image
            offset_x: X offset in full image
            offset_y: Y offset in full image
            region_id: Region identifier
            
        Returns:
            List of OCR results with adjusted coordinates
        """
        # Try multiple preprocessing strategies
        strategies = [
            "original",
            "gray_2x_upscale",
            "otsu_threshold",
            "clahe"
        ]
        
        all_detections = []
        
        for strategy in strategies:
            processed = self.ocr._preprocess(region, strategy)
            
            # Convert to PIL
            from PIL import Image
            pil_img = Image.fromarray(processed)
            
            # Try different PSM modes for small regions
            for psm in [6, 7, 13]:  # Single uniform block, single line, raw line
                try:
                    import pytesseract
                    config = f'--psm {psm} --oem 3'
                    
                    data = pytesseract.image_to_data(
                        pil_img,
                        config=config,
                        output_type=pytesseract.Output.DICT
                    )
                    
                    n_boxes = len(data['text'])
                    
                    for i in range(n_boxes):
                        text = data['text'][i].strip()
                        conf = float(data['conf'][i])
                        
                        if not text or conf < 30.0:
                            continue
                        
                        # Adjust coordinates to full image
                        x = data['left'][i]
                        y = data['top'][i]
                        w = data['width'][i]
                        h = data['height'][i]
                        
                        # Scale if upsampled
                        if '2x' in strategy:
                            x, y, w, h = x // 2, y // 2, w // 2, h // 2
                        
                        # Add offset
                        x += offset_x
                        y += offset_y
                        
                        result = OCRResult(
                            text=text,
                            bbox=(x, y, w, h),
                            confidence=conf / 100.0,
                            method=f"region{region_id}_{strategy}_psm{psm}"
                        )
                        all_detections.append(result)
                
                except Exception as e:
                    continue  # Try next configuration
        
        # Deduplicate within region
        return self._deduplicate_region_results(all_detections)
    
    def _deduplicate_region_results(
        self,
        results: List[OCRResult]
    ) -> List[OCRResult]:
        """Deduplicate OCR results within a region."""
        if not results:
            return []
        
        # Group by text (case-insensitive)
        text_groups = {}
        for r in results:
            key = r.text.lower()
            if key not in text_groups:
                text_groups[key] = []
            text_groups[key].append(r)
        
        # Keep highest confidence for each text
        deduplicated = []
        for text_key, group in text_groups.items():
            group.sort(key=lambda r: r.confidence, reverse=True)
            deduplicated.append(group[0])
        
        return deduplicated


def test_region_ocr():
    """Test region-based OCR."""
    import sys
    from PIL import Image
    
    # Import shape detector from baseline
    from shape_detector import ShapeDetector
    
    if len(sys.argv) < 2:
        print("Usage: python region_ocr.py <image_path>")
        sys.exit(1)
    
    image_path = sys.argv[1]
    
    # Load image
    pil_img = Image.open(image_path)
    if pil_img.mode != 'RGB':
        pil_img = pil_img.convert('RGB')
    img_array = np.array(pil_img)
    
    # Detect shapes first
    shape_detector = ShapeDetector(min_area=500)
    shapes = shape_detector.detect_shapes(img_array)
    print(f"Detected {len(shapes)} shapes")
    
    # Run region-based OCR
    region_ocr = RegionOCR(tesseract_cmd=r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    results = region_ocr.extract_from_regions(img_array, shapes)
    
    print(f"\n=== Region-Based OCR Results ===")
    print(f"Total detections: {len(results)}")
    
    for r in results:
        print(f"  '{r.text}' (conf: {r.confidence:.2f}, method: {r.method})")


if __name__ == "__main__":
    test_region_ocr()
