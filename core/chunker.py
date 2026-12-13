"""Page-aware and paragraph-aware text chunker for accurate RAG citations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from core.parser import ParsedPage


@dataclass
class TextChunk:
    chunk_id: str
    doc_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    used_ocr: bool = False
    has_tables: bool = False


def chunk_pages(
    pages: List[ParsedPage],
    chunk_size: int = 1200,
    chunk_overlap: int = 200,
) -> List[TextChunk]:
    """Split parsed pages into overlapping chunks while preserving page boundaries."""
    chunks: List[TextChunk] = []
    global_idx = 0

    for page in pages:
        text = page.text.strip()
        if not text:
            continue

        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        current_parts: List[str] = []
        current_len = 0

        for para in paragraphs:
            if len(para) > chunk_size:
                if current_parts:
                    chunks.append(_make_chunk(page, global_idx, "\n\n".join(current_parts)))
                    global_idx += 1
                    current_parts = []
                    current_len = 0
                for sub in _split_long_text(para, chunk_size, chunk_overlap):
                    chunks.append(_make_chunk(page, global_idx, sub))
                    global_idx += 1
                continue

            added_len = len(para) + (2 if current_parts else 0)
            if current_len + added_len > chunk_size and current_parts:
                joined = "\n\n".join(current_parts)
                chunks.append(_make_chunk(page, global_idx, joined))
                global_idx += 1

                # Keep trailing overlap from previous chunk
                overlap_text = joined[-chunk_overlap:].strip()
                current_parts = [overlap_text, para] if overlap_text else [para]
                current_len = sum(len(p) for p in current_parts) + 2
            else:
                current_parts.append(para)
                current_len += added_len

        if current_parts:
            chunks.append(_make_chunk(page, global_idx, "\n\n".join(current_parts)))
            global_idx += 1

    return chunks


def _make_chunk(page: ParsedPage, index: int, text: str) -> TextChunk:
    return TextChunk(
        chunk_id=f"{page.doc_id}_p{page.page_number}_c{index}",
        doc_id=page.doc_id,
        filename=page.filename,
        page_number=page.page_number,
        chunk_index=index,
        text=text,
        used_ocr=page.used_ocr,
        has_tables=page.has_tables,
    )


def _split_long_text(text: str, chunk_size: int, overlap: int) -> List[str]:
    pieces: List[str] = []
    start = 0
    step = max(1, chunk_size - overlap)
    while start < len(text):
        piece = text[start : start + chunk_size].strip()
        if piece:
            pieces.append(piece)
        start += step
    return pieces
