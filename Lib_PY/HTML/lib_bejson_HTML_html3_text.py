"""
Library:         lib_bejson_HTML_html3_text.py
Family:          HTML
Module Purpose:  Implements runtime functionality and logic for lib_bejson_HTML_html3_text.py.
Architecture:    BEJSON 104 Ecosystem Component maintaining strict schema integrity, field map caching, and standardized runtime contracts.
Version:         3.0.0
Release_Version: 300
Date:            2026-06-10
Author:          Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Format_Creator:  Elton Boehnen
RELATIONAL_ID:   3c301f46-f971-40fe-a8a3-8eabd9704d1a
"""

import html as html_mod
import logging

VERSION = "3.0.0"
SCRIPT_NAME = "lib_bejson_HTML_html3_text.py"
RELATIONAL_ID = "e5f6g7h8-1i2j-3k4l-5m6n-7o8p9q0r1s2t"

# Try to import markdown
try:
    import markdown
    HAS_MARKDOWN = True
except ImportError:
    HAS_MARKDOWN = False
    logging.warning("[HTML3] python-markdown not found. Falling back to basic text rendering.")

def html_render_text(text: str) -> str:
    """
    Renders text as HTML. 
    If markdown is available, it processes markdown.
    Otherwise, it performs basic paragraph and line break conversion.
    """
    if not text:
        return ""
    
    if HAS_MARKDOWN:
        try:
            # Render markdown with common extensions
            return markdown.markdown(text, extensions=['fenced_code', 'tables', 'nl2br'])
        except Exception as e:
            logging.error(f"[HTML3] Markdown rendering failed: {e}")
            # Fallback to basic if markdown fails
    
    # Basic Fallback: HTML Escape + Paragraphs + Line Breaks
    # 1. Escape HTML to prevent XSS if we are in fallback mode
    # (Note: Markdown library handles this via its own logic/extensions if configured, 
    # but here we are in the 'no markdown' branch).
    safe_text = html_mod.escape(text)
    
    # 2. Convert double newlines to paragraphs
    paragraphs = safe_text.split("\n\n")
    html_paragraphs = [f"<p>{p.replace(chr(10), '<br>')}</p>" for p in paragraphs if p.strip()]
    
    return "\n".join(html_paragraphs)

def is_html(text: str) -> bool:
    """Simple heuristic to check if text contains HTML tags."""
    return "<" in text and ">" in text