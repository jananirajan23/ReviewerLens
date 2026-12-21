# Installation Guide for Architecture Extraction Research

## Required External Dependencies

This research prototype requires two external tools that cannot be installed via pip:

### 1. Tesseract OCR (Required)

Tesseract is needed for text extraction from diagrams.

**Windows Installation:**

1. Download the installer from: https://github.com/UB-Mannheim/tesseract/wiki
   - Recommended: `tesseract-ocr-w64-setup-5.3.3.20231005.exe` or later
   
2. Run the installer
   - Default installation path: `C:\Program Files\Tesseract-OCR`
   - Make sure to select "Add to PATH" during installation
   
3. Verify installation:
   ```powershell
   tesseract --version
   ```
   
4. If not in PATH, add manually:
   - Open "Environment Variables"
   - Add `C:\Program Files\Tesseract-OCR` to System PATH
   - Restart PowerShell/Terminal

### 2. Poppler (Optional, for PDF support)

Poppler is needed to convert PDF pages to images.

**Windows Installation:**

1. Download from: https://github.com/oschwartz10612/poppler-windows/releases/
   - Latest release (e.g., `Release-24.08.0-0.zip`)
   
2. Extract to a permanent location:
   - Recommended: `C:\Program Files\poppler`
   
3. Add `bin` folder to PATH:
   - Add `C:\Program Files\poppler\Library\bin` to System PATH
   - Restart PowerShell/Terminal
   
4. Verify installation:
   ```powershell
   pdfinfo -v
   ```

## Python Dependencies

Already installed via pip (see `requirements_research.txt`):

```bash
cd backend/research/architecture_extraction
pip install -r requirements_research.txt
```

## Verification

Run the dependency checker:

```bash
python check_dependencies.py
```

You should see:
```
✓ Tesseract installed: tesseract 5.3.3
✓ Poppler installed: pdfinfo version X.X.X
✓ Ready to run feasibility study!
```

## Troubleshooting

### Tesseract not found after installation

1. Verify installation directory exists
2. Check PATH environment variable
3. Restart terminal/PowerShell
4. Try specifying path manually in code:
   ```python
   pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
   ```

### Poppler not found

1. Verify extraction path
2. Make sure you added the `bin` subfolder to PATH (not the root folder)
3. Restart terminal/PowerShell

### Import errors

If you get import errors for cv2 or pytesseract:
```bash
pip install --upgrade opencv-python pytesseract
```

## Alternative: Run Without External Dependencies

If you cannot install Tesseract/Poppler, you can:

1. Use the simulation mode (generates mock data for testing architecture)
2. Run the extraction on a machine that has these tools
3. Use cloud-based OCR services (would require code modifications)

## Next Steps

Once dependencies are installed, run the feasibility study:

```bash
python run_feasibility_study.py
```

Outputs will be generated in the `output/` directory.
