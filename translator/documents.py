"""Getting text out of PDF, Word, image and text files, and saving results."""
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import languages, ocr

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".gif"}
TEXT_EXT = {".txt", ".md", ".csv", ".srt"}
SUPPORTED = IMAGE_EXT | TEXT_EXT | {".pdf", ".docx"}

Progress = Optional[Callable[[str, int, int], None]]


def _read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1256", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_docx(path: Path) -> str:
    import docx
    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            cells = []
            for c in row.cells:
                if c.text.strip() and c.text not in cells:
                    cells.append(c.text.strip())
            if cells:
                parts.append(" | ".join(cells))
    # join, keeping empty lines as paragraph breaks
    text = "\n".join(parts)
    return "\n\n".join(p.strip() for p in text.split("\n") if p.strip())


def _read_pdf(path: Path, src: str, deep: bool, progress: Progress, cancelled=None) -> str:
    import fitz  # PyMuPDF
    pages = []
    with fitz.open(str(path)) as pdf:
        n = len(pdf)
        lang = None
        for i, page in enumerate(pdf):
            if cancelled and cancelled():
                raise InterruptedError
            if progress:
                progress(f"Reading page {i + 1} of {n}", i, n)
            text = page.get_text("text").strip()
            if len(text) >= 30 and "\ufffd" not in text[:200]:
                pages.append(text)
                continue
            # scanned page: render it at high resolution and OCR it
            pix = page.get_pixmap(dpi=300, colorspace=fitz.csGRAY)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
            if lang is None:
                lang = ocr.ocr_languages(src, img)
            text, _ = ocr.read_image(img, src, deep, lang=lang, cancelled=cancelled)
            pages.append(text)
        if progress:
            progress("Done", n, n)
    return "\n\n".join(p for p in pages if p)


def extract_text(path, src: str = languages.AUTO, deep: bool = False, progress: Progress = None,
                 cancelled=None) -> str:
    """Return the text of a file, using OCR where needed."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in TEXT_EXT:
        return _read_text_file(path)
    if ext == ".docx":
        return _read_docx(path)
    if ext == ".pdf":
        return _read_pdf(path, src, deep, progress, cancelled)
    if ext in IMAGE_EXT:
        if progress:
            progress("Reading image", 0, 1)
        text, _ = ocr.read_image(path, src, deep, cancelled=cancelled)
        return text
    if ext == ".doc":
        raise ValueError("Old .doc files are not supported. Open it in Word and save it as .docx first.")
    raise ValueError(f"Unsupported file type: {ext}")


def save_result(text: str, path, rtl: bool = False) -> None:
    path = Path(path)
    if path.suffix.lower() == ".docx":
        import docx
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        d = docx.Document()
        for para in text.split("\n"):
            p = d.add_paragraph(para)
            if rtl:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                bidi = OxmlElement("w:bidi")
                p._p.get_or_add_pPr().append(bidi)
                for run in p.runs:
                    rpr = run._r.get_or_add_rPr()
                    rtl_el = OxmlElement("w:rtl")
                    rpr.append(rtl_el)
        d.save(str(path))
    else:
        path.write_text(text, encoding="utf-8-sig" if path.suffix.lower() == ".txt" else "utf-8")
