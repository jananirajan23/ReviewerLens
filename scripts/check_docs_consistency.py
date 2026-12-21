#!/usr/bin/env python3
"""
CI Documentation-Consistency Check Script

This script verifies that heading variants documented in SECTION_DATA_REQUIREMENTS.md
match the actual heading variants defined in the extraction code.

Purpose:
- Prevent documentation drift
- Ensure students receive accurate PDF format guidance
- Catch missing heading variants during development

Usage:
    python scripts/check_docs_consistency.py

Exit Codes:
    0 - All checks passed
    1 - Inconsistencies found between code and documentation

Run in CI:
    Add to .github/workflows/ci.yml or similar CI configuration
"""

import re
import sys
from pathlib import Path
from typing import Dict, List, Set


# ── Configuration ─────────────────────────────────────────────────────────────

REPO_ROOT = Path(__file__).parent.parent
EXTRACTOR_FILE = REPO_ROOT / "backend" / "app" / "services" / "project_context_extractor.py"
DOCS_FILE = REPO_ROOT / "docs" / "SECTION_DATA_REQUIREMENTS.md"

SECTION_HEADING_VARS = {
    "Title": "_TITLE_HEADINGS",
    "Problem Statement": "_PROBLEM_HEADINGS",
    "Objectives": "_OBJECTIVES_HEADINGS",
    "Proposed Approach": "_APPROACH_HEADINGS",
    "Literature Survey": "_LITERATURE_HEADINGS",
    "Research Gap": "_GAP_HEADINGS",
    "References": "N/A",  # References use direct string matching, not a list
}


# ── Helper Functions ──────────────────────────────────────────────────────────

def extract_code_headings(filepath: Path, var_name: str) -> Set[str]:
    """Extract heading variants from a Python list variable in code."""
    if var_name == "N/A":
        return {"References", "Bibliography"}  # Hardcoded in code

    content = filepath.read_text(encoding="utf-8")
    
    # Match pattern like:
    # _TITLE_HEADINGS = [
    #     "title",
    #     "project title",
    #     ...
    # ]
    pattern = rf'{var_name}\s*=\s*\[(.*?)\]'
    match = re.search(pattern, content, re.DOTALL)
    
    if not match:
        print(f"❌ ERROR: Could not find {var_name} in {filepath}")
        return set()
    
    list_content = match.group(1)
    
    # Extract all strings from the list
    headings = re.findall(r'["\']([^"\']+)["\']', list_content)
    
    return set(h.strip() for h in headings)


def extract_docs_headings(filepath: Path, section_name: str) -> Set[str]:
    """Extract heading variants from the documentation file."""
    content = filepath.read_text(encoding="utf-8")
    
    # Find the section in the docs
    # Look for heading like "## Section X: Title"
    section_pattern = rf'## Section \d+: {re.escape(section_name)}(.*?)(?=## Section|\Z)'
    section_match = re.search(section_pattern, content, re.DOTALL)
    
    if not section_match:
        print(f"❌ ERROR: Could not find section '{section_name}' in {filepath}")
        return set()
    
    section_content = section_match.group(1)
    
    # Find the "Heading Variants Recognized" subsection
    variants_pattern = r'### Heading Variants Recognized(.*?)(?=###|\Z)'
    variants_match = re.search(variants_pattern, section_content, re.DOTALL)
    
    if not variants_match:
        print(f"❌ ERROR: Could not find 'Heading Variants Recognized' in section '{section_name}'")
        return set()
    
    variants_content = variants_match.group(1)
    
    # Extract bullet points or quoted items
    # Match patterns like:
    # - "Title"
    # - "Project Title"
    headings = re.findall(r'[-*]\s*["\']([^"\']+)["\']', variants_content)
    
    return set(h.strip() for h in headings)


def normalize_heading(heading: str) -> str:
    """Normalize heading for case-insensitive comparison."""
    return heading.lower().strip()


def compare_headings(code_headings: Set[str], docs_headings: Set[str], section_name: str) -> bool:
    """Compare code and docs headings, return True if consistent."""
    code_normalized = {normalize_heading(h) for h in code_headings}
    docs_normalized = {normalize_heading(h) for h in docs_headings}
    
    in_code_only = code_normalized - docs_normalized
    in_docs_only = docs_normalized - code_normalized
    
    if not in_code_only and not in_docs_only:
        print(f"✅ {section_name}: Code and docs are consistent ({len(code_headings)} variants)")
        return True
    
    print(f"\n❌ {section_name}: INCONSISTENCIES FOUND")
    
    if in_code_only:
        print(f"   Headings in code but NOT in docs:")
        for h in sorted(in_code_only):
            print(f"      - {h}")
    
    if in_docs_only:
        print(f"   Headings in docs but NOT in code:")
        for h in sorted(in_docs_only):
            print(f"      - {h}")
    
    return False


# ── Main Script ───────────────────────────────────────────────────────────────

def main():
    print("=" * 80)
    print("Documentation Consistency Check")
    print("=" * 80)
    print(f"Extractor Code: {EXTRACTOR_FILE}")
    print(f"Documentation:  {DOCS_FILE}")
    print()
    
    if not EXTRACTOR_FILE.exists():
        print(f"❌ ERROR: Extractor file not found: {EXTRACTOR_FILE}")
        return 1
    
    if not DOCS_FILE.exists():
        print(f"❌ ERROR: Documentation file not found: {DOCS_FILE}")
        return 1
    
    all_consistent = True
    
    for section_name, var_name in SECTION_HEADING_VARS.items():
        code_headings = extract_code_headings(EXTRACTOR_FILE, var_name)
        docs_headings = extract_docs_headings(DOCS_FILE, section_name)
        
        if not code_headings or not docs_headings:
            all_consistent = False
            continue
        
        is_consistent = compare_headings(code_headings, docs_headings, section_name)
        if not is_consistent:
            all_consistent = False
    
    print()
    print("=" * 80)
    
    if all_consistent:
        print("✅ ALL CHECKS PASSED — Code and documentation are consistent")
        print("=" * 80)
        return 0
    else:
        print("❌ CHECKS FAILED — Inconsistencies found between code and documentation")
        print()
        print("Action Required:")
        print("1. Update SECTION_DATA_REQUIREMENTS.md to match code, OR")
        print("2. Update project_context_extractor.py to match documentation")
        print("=" * 80)
        return 1


if __name__ == "__main__":
    sys.exit(main())
