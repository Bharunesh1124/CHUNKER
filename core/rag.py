"""RAG Q&A pipeline with strict grounding and page-level citations."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.llm import LLMClient
from core.retriever import HybridRetriever, RetrievedChunk

SYSTEM_PROMPT = """You are a precise document assistant.
Answer the user's question using ONLY the provided context snippets.
Rules:
1. ALWAYS format your answer as clear, scannable bullet points (using `- `) instead of long paragraphs.
2. Put a short bold heading or key term at the start of each bullet point when helpful.
3. Always cite your sources inline at the end of each point using [filename, p. X] (for example: [invoice.pdf, p. 2]).
4. If the answer is not in the provided context, say: "I couldn't find that in the uploaded documents."
5. Be concise, accurate, and preserve numbers, dates, and table values exactly."""


def _format_context(chunks: List[RetrievedChunk]) -> str:
    blocks = []
    for idx, c in enumerate(chunks, start=1):
        blocks.append(
            f"--- Source {idx}: [{c.filename}, p. {c.page_number}] ---\n{c.text}"
        )
    return "\n\n".join(blocks)


async def answer_question(
    question: str,
    retriever: HybridRetriever,
    llm: LLMClient,
    doc_ids: Optional[List[str]] = None,
    top_k: int = 5,
) -> Dict[str, Any]:
    chunks = retriever.search(query=question, top_k=top_k, doc_ids=doc_ids)
    if not chunks:
        return {
            "answer": "No indexed documents found. Upload a PDF, image, or text file first.",
            "sources": [],
        }

    context_str = _format_context(chunks)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"Context:\n{context_str}\n\nQuestion: {question}",
        },
    ]

    answer = await llm.chat(messages=messages, temperature=0.1)
    sources = [
        {
            "chunk_id": c.chunk_id,
            "doc_id": c.doc_id,
            "filename": c.filename,
            "page_number": c.page_number,
            "score": c.score,
            "used_ocr": c.used_ocr,
            "has_tables": c.has_tables,
            "snippet": c.text[:350] + ("..." if len(c.text) > 350 else ""),
        }
        for c in chunks
    ]
    return {"answer": answer, "sources": sources}
