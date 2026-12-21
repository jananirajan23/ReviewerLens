"""
PDF to image conversion with proper resolution preservation.
Phase 1: Input handling for PDF files.
"""
import os
from typing import List, Tuple
from pathlib import Path
import numpy as np
from PIL import Image

try:
    from pdf2image import convert_from_path
    PDF_SUPPORT = True
except ImportError:
    PDF_SUPPORT = False
    print("Warning: pdf2image not installed. PDF support disabled.")


class PDFProcessor:
    """Process PDF files and convert to images."""
    
    def __init__(self, dpi: int = 300):
        """
        Initialize PDF processor.
        
        Args:
            dpi: Resolution for PDF rendering (default 300 for good quality)
        """
        if not PDF_SUPPORT:
            raise ImportError(
                "pdf2image is required for PDF support. "
                "Install with: pip install pdf2image\n"
                "Also requires poppler: https://github.com/oschwartz10612/poppler-windows/releases/"
            )
        self.dpi = dpi
    
    def pdf_to_images(self, pdf_path: str) -> List[Tuple[np.ndarray, int]]:
        """
        Convert PDF to list of images.
        
        Args:
            pdf_path: Path to PDF file
            
        Returns:
            List of tuples (image_array, page_number)
        """
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF file not found: {pdf_path}")
        
        print(f"Converting PDF: {pdf_path} at {self.dpi} DPI...")
        
        try:
            # Convert PDF pages to PIL Images
            pil_images = convert_from_path(
                pdf_path,
                dpi=self.dpi,
                fmt='png'
            )
            
            # Convert PIL Images to numpy arrays
            images = []
            for page_num, pil_img in enumerate(pil_images, start=1):
                # Convert to RGB if not already
                if pil_img.mode != 'RGB':
                    pil_img = pil_img.convert('RGB')
                
                # Convert to numpy array
                img_array = np.array(pil_img)
                images.append((img_array, page_num))
                
                print(f"  Page {page_num}: {img_array.shape[1]}x{img_array.shape[0]} pixels")
            
            print(f"Successfully converted {len(images)} pages")
            return images
            
        except Exception as e:
            raise RuntimeError(f"Failed to convert PDF: {str(e)}")
    
    def load_image(self, image_path: str) -> Tuple[np.ndarray, int]:
        """
        Load a single image file.
        
        Args:
            image_path: Path to image file
            
        Returns:
            Tuple of (image_array, page_number=1)
        """
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Image file not found: {image_path}")
        
        # Load image
        pil_img = Image.open(image_path)
        
        # Convert to RGB if needed
        if pil_img.mode != 'RGB':
            pil_img = pil_img.convert('RGB')
        
        img_array = np.array(pil_img)
        print(f"Loaded image: {image_path} - {img_array.shape[1]}x{img_array.shape[0]} pixels")
        
        return (img_array, 1)
    
    def process_input(self, input_path: str) -> List[Tuple[np.ndarray, int, str]]:
        """
        Process input file (PDF or image) and return list of images.
        
        Args:
            input_path: Path to PDF or image file
            
        Returns:
            List of tuples (image_array, page_number, source_name)
        """
        path = Path(input_path)
        
        if not path.exists():
            raise FileNotFoundError(f"Input file not found: {input_path}")
        
        ext = path.suffix.lower()
        base_name = path.stem
        
        # Handle PDF
        if ext == '.pdf':
            if not PDF_SUPPORT:
                raise ImportError("PDF support not available")
            
            images = self.pdf_to_images(str(path))
            return [(img, page, f"{base_name}_page{page}") 
                    for img, page in images]
        
        # Handle image files
        elif ext in ['.png', '.jpg', '.jpeg', '.bmp', '.tiff']:
            img, page = self.load_image(str(path))
            return [(img, page, base_name)]
        
        else:
            raise ValueError(f"Unsupported file format: {ext}")


def test_pdf_processor():
    """Test PDF processor functionality."""
    processor = PDFProcessor(dpi=300)
    
    # Test with sample PDF
    test_pdf = "test_sample.pdf"
    if os.path.exists(test_pdf):
        images = processor.process_input(test_pdf)
        print(f"\nProcessed {len(images)} page(s)")
        for img, page, name in images:
            print(f"  {name}: shape={img.shape}, dtype={img.dtype}")
    else:
        print(f"Test PDF not found: {test_pdf}")


if __name__ == "__main__":
    test_pdf_processor()
