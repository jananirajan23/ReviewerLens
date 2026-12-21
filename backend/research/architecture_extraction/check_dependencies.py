"""
Check if external dependencies (Tesseract, Poppler) are installed.
"""
import sys
import subprocess


def check_tesseract():
    """Check if Tesseract OCR is installed."""
    try:
        result = subprocess.run(
            ["tesseract", "--version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            version = result.stdout.split('\n')[0]
            print(f"✓ Tesseract installed: {version}")
            return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    
    print("✗ Tesseract OCR not found")
    print("\nPlease install Tesseract:")
    print("  Windows: https://github.com/UB-Mannheim/tesseract/wiki")
    print("  Download installer and add to PATH: C:\\Program Files\\Tesseract-OCR")
    return False


def check_poppler():
    """Check if Poppler (for PDF support) is installed."""
    try:
        result = subprocess.run(
            ["pdfinfo", "-v"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            version_line = result.stdout.split('\n')[0] if result.stdout else result.stderr.split('\n')[0]
            print(f"✓ Poppler installed: {version_line}")
            return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    
    print("⚠ Poppler not found (PDF support will be limited)")
    print("\nTo enable PDF support:")
    print("  Windows: https://github.com/oschwartz10612/poppler-windows/releases/")
    print("  Download, extract, and add bin folder to PATH")
    return False


def main():
    """Check all dependencies."""
    print("Checking dependencies...\n")
    
    tesseract_ok = check_tesseract()
    print()
    poppler_ok = check_poppler()
    
    print("\n" + "="*60)
    if tesseract_ok:
        print("✓ Ready to run feasibility study!")
        if not poppler_ok:
            print("  Note: PDF support disabled, but PNG/JPG will work")
        sys.exit(0)
    else:
        print("✗ Please install Tesseract before running the study")
        sys.exit(1)


if __name__ == "__main__":
    main()
