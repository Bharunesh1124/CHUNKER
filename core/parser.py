"""Layout-aware PDF, image, and text parser with automatic CPU OCR fallback."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import List

import pymupdf
import pdfplumber

_ocr_engine = None


def _get_ocr_engine():
    """Lazy-load RapidOCR on CPU only when a scanned page or image is encountered."""
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
    return _ocr_engine


def _run_ocr_on_bytes(image_bytes: bytes) -> str:
    ocr = _get_ocr_engine()
    result, _ = ocr(image_bytes)
    if not result:
        return ""
    return "\n".join(line[1] for line in result if line and len(line) > 1).strip()


def _table_to_markdown(table: list[list[str | None]]) -> str:
    if not table:
        return ""
    cleaned = [
        [("" if cell is None else str(cell).replace("\n", " ").strip()) for cell in row]
        for row in table
        if any(cell is not None and str(cell).strip() for cell in row)
    ]
    if not cleaned:
        return ""
    col_count = max(len(r) for r in cleaned)
    normalized = [r + [""] * (col_count - len(r)) for r in cleaned]
    header = "| " + " | ".join(normalized[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(row) + " |" for row in normalized[1:]]
    return "\n".join([header, sep, *body])


@dataclass
class ParsedPage:
    doc_id: str
    filename: str
    page_number: int
    text: str
    used_ocr: bool = False
    has_tables: bool = False


def compute_doc_id(file_path: Path) -> str:
    digest = hashlib.sha256(file_path.read_bytes()).hexdigest()[:12]
    return f"{file_path.stem}_{digest}"


def parse_file(file_path: Path) -> List[ParsedPage]:
    """Parse a PDF, image (.png/.jpg/.webp), or text (.txt/.md) file into pages."""
    suffix = file_path.suffix.lower()
    doc_id = compute_doc_id(file_path)

    if suffix == ".pdf":
        return _parse_pdf(file_path, doc_id)
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}:
        text = _run_ocr_on_bytes(file_path.read_bytes())
        return [
            ParsedPage(
                doc_id=doc_id,
                filename=file_path.name,
                page_number=1,
                text=text or "[Image contained no readable OCR text]",
                used_ocr=True,
            )
        ]
    if suffix in {".txt", ".md", ".csv", ".json"}:
        content = file_path.read_text(encoding="utf-8", errors="replace").strip()
        return [
            ParsedPage(
                doc_id=doc_id,
                filename=file_path.name,
                page_number=1,
                text=content,
            )
        ]
    raise ValueError(f"Unsupported file type: {suffix}")


def _parse_pdf(file_path: Path, doc_id: str) -> List[ParsedPage]:
    pages: List[ParsedPage] = []
    fitz_doc = pymupdf.open(str(file_path))

    try:
        with pdfplumber.open(str(file_path)) as plumber_doc:
            for idx in range(len(fitz_doc)):
                page_num = idx + 1
                fitz_page = fitz_doc[idx]
                raw_text = fitz_page.get_text("text").strip()
                used_ocr = False

                # Trigger CPU OCR automatically on scanned / image-only pages
                if len(raw_text) < 30:
                    pix = fitz_page.get_pixmap(dpi=200)
                    ocr_text = _run_ocr_on_bytes(pix.tobytes("png"))
                    if ocr_text:
                        raw_text = ocr_text
                        used_ocr = True

                # Extract structured tables if present
                table_blocks: List[str] = []
                if idx < len(plumber_doc.pages):
                    try:
                        tables = plumber_doc.pages[idx].extract_tables() or []
                        for tbl in tables:
                            md = _table_to_markdown(tbl)
                            if md:
                                table_blocks.append(md)
                    except Exception:
                        pass

                combined = raw_text
                if table_blocks:
                    combined = (
                        f"{raw_text}\n\n### Extracted Tables\n\n"
                        + "\n\n".join(table_blocks)
                    ).strip()

                if combined:
                    pages.append(
                        ParsedPage(
                            doc_id=doc_id,
                            filename=file_path.name,
                            page_number=page_num,
                            text=combined,
                            used_ocr=used_ocr,
                            has_tables=bool(table_blocks),
                        )
                    )
    finally:
        fitz_doc.close()

    return pages
