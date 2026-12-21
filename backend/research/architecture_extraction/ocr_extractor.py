"""
OCR text extraction with bounding boxes and confidence scores.
Phase 2: OCR detection using Tesseract.
"""
import numpy as np
from typing import List
from models import OCRDetection, BBox

try:
    import pytesseract
    from PIL import Image
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    print("Warning: pytesseract not installed. OCR disabled.")


class OCRExtractor:
    """Extract text from images using Tesseract OCR."""
    
    def __init__(self, tesseract_cmd: str = None, min_confidence: float = 30.0):
        """
        Initialize OCR extractor.
        
        Args:
            tesseract_cmd: Path to tesseract executable (optional)
            min_confidence: Minimum confidence threshold (0-100)
        """
        if not OCR_AVAILABLE:
            raise ImportError(
                "pytesseract is required. Install with: pip install pytesseract\n"
                "Also requires Tesseract OCR: https://github.com/UB-Mannheim/tesseract/wiki"
            )
        
        # Set tesseract command path if provided
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        
        self.min_confidence = min_confidence
        
        # Verify tesseract is accessible
        try:
            version = pytesseract.get_tesseract_version()
            print(f"Tesseract version: {version}")
        except Exception as e:
            raise RuntimeError(
                f"Tesseract not found or not accessible: {str(e)}\n"
                "Please install Tesseract and add to PATH."
            )
    
    def extract_text(self, image: np.ndarray, page: int = 1) -> List[OCRDetection]:
        """
        Extract text with bounding boxes from image.
        
        Args:
            image: Input image as numpy array (RGB)
            page: Page number for tracking
            
        Returns:
            List of OCRDetection objects
        """
        # Convert numpy array to PIL Image
        pil_image = Image.fromarray(image)
        
        # Get detailed OCR data
        # Output includes: level, page_num, block_num, par_num, line_num, 
        #                  word_num, left, top, width, height, conf, text
        ocr_data = pytesseract.image_to_data(
            pil_image,
            output_type=pytesseract.Output.DICT,
            config='--psm 11'  # Sparse text mode - good for diagrams
        )
        
        detections = []
        n_boxes = len(ocr_data['text'])
        
        for i in range(n_boxes):
            # Get confidence (convert to 0-1 scale)
            conf = float(ocr_data['conf'][i])
            
            # Skip low confidence or empty text
            if conf < self.min_confidence:
                continue
            
            text = ocr_data['text'][i].strip()
            if not text:
                continue
            
            # Get bounding box
            x = ocr_data['left'][i]
            y = ocr_data['top'][i]
            w = ocr_data['width'][i]
            h = ocr_data['height'][i]
            
            bbox = BBox(
                x_min=x,
                y_min=y,
                x_max=x + w,
                y_max=y + h
            )
            
            # Create detection
            detection = OCRDetection(
                text=text,
                bbox=bbox,
                confidence=conf / 100.0,  # Normalize to 0-1
                page=page
            )
            
            detections.append(detection)
        
        print(f"  OCR: Found {len(detections)} text detections (min_conf={self.min_confidence})")
        
        return detections
    
    def extract_with_grouping(self, image: np.ndarray, page: int = 1) -> List[OCRDetection]:
        """
        Extract text and attempt to group nearby words into phrases.
        Useful for component labels that span multiple words.
        
        Args:
            image: Input image as numpy array
            page: Page number
            
        Returns:
            List of OCRDetection objects (may be grouped)
        """
        # First get individual detections
        detections = self.extract_text(image, page)
        
        if not detections:
            return []
        
        # Sort by vertical position (top to bottom)
        detections.sort(key=lambda d: (d.bbox.y_min, d.bbox.x_min))
        
        # Group nearby text on same line
        grouped = []
        current_group = [detections[0]]
        
        for i in range(1, len(detections)):
            curr = detections[i]
            prev = current_group[-1]
            
            # Check if on same line (vertical proximity)
            vertical_overlap = abs(curr.bbox.y_min - prev.bbox.y_min) < prev.bbox.height * 0.5
            
            # Check if horizontally close
            horizontal_gap = curr.bbox.x_min - prev.bbox.x_max
            close_horizontal = horizontal_gap < prev.bbox.width * 1.5
            
            if vertical_overlap and close_horizontal:
                # Add to current group
                current_group.append(curr)
            else:
                # Finalize current group
                if len(current_group) > 1:
                    grouped.append(self._merge_detections(current_group))
                else:
                    grouped.append(current_group[0])
                
                # Start new group
                current_group = [curr]
        
        # Add last group
        if current_group:
            if len(current_group) > 1:
                grouped.append(self._merge_detections(current_group))
            else:
                grouped.append(current_group[0])
        
        print(f"  OCR: Grouped {len(detections)} detections into {len(grouped)} text items")
        
        return grouped
    
    def _merge_detections(self, detections: List[OCRDetection]) -> OCRDetection:
        """Merge multiple detections into one."""
        # Combine text
        text = ' '.join(d.text for d in detections)
        
        # Compute merged bounding box
        x_min = min(d.bbox.x_min for d in detections)
        y_min = min(d.bbox.y_min for d in detections)
        x_max = max(d.bbox.x_max for d in detections)
        y_max = max(d.bbox.y_max for d in detections)
        
        merged_bbox = BBox(x_min, y_min, x_max, y_max)
        
        # Average confidence
        avg_confidence = sum(d.confidence for d in detections) / len(detections)
        
        return OCRDetection(
            text=text,
            bbox=merged_bbox,
            confidence=avg_confidence,
            page=detections[0].page
        )


def test_ocr_extractor():
    """Test OCR extraction."""
    import cv2
    
    extractor = OCRExtractor(min_confidence=30.0)
    
    # Create test image with text
    test_img = np.ones((300, 400, 3), dtype=np.uint8) * 255
    cv2.putText(test_img, "Test Component", (50, 100), 
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
    cv2.putText(test_img, "Database", (50, 200),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
    
    detections = extractor.extract_text(test_img)
    
    print(f"\nFound {len(detections)} text items:")
    for det in detections:
        print(f"  '{det.text}' at {det.bbox.to_list()} (conf={det.confidence:.2f})")


if __name__ == "__main__":
    test_ocr_extractor()
