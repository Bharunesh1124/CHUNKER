"""Schema-driven structured JSON/CSV extractor powered by RAG + Ollama JSON Schema."""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, List, Optional

from core.llm import LLMClient
from core.retriever import HybridRetriever, RetrievedChunk

PRESET_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "invoice": {
        "label": "Invoice / Receipt",
        "description": "Extract vendor, invoice number, dates, totals, and line items.",
        "schema": {
            "type": "object",
            "properties": {
                "vendor_name": {"type": ["string", "null"]},
                "invoice_number": {"type": ["string", "null"]},
                "invoice_date": {"type": ["string", "null"]},
                "due_date": {"type": ["string", "null"]},
                "currency": {"type": ["string", "null"]},
                "subtotal": {"type": ["number", "string", "null"]},
                "tax": {"type": ["number", "string", "null"]},
                "total_amount": {"type": ["number", "string", "null"]},
                "line_items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "description": {"type": "string"},
                            "quantity": {"type": ["number", "string", "null"]},
                            "unit_price": {"type": ["number", "string", "null"]},
                            "amount": {"type": ["number", "string", "null"]},
                        },
                        "required": ["description"],
                    },
                },
            },
            "required": ["vendor_name", "invoice_number", "total_amount", "line_items"],
        },
    },
    "resume": {
        "label": "Resume / CV",
        "description": "Extract candidate contact info, skills, experience, and education.",
        "schema": {
            "type": "object",
            "properties": {
                "full_name": {"type": ["string", "null"]},
                "email": {"type": ["string", "null"]},
                "phone": {"type": ["string", "null"]},
                "location": {"type": ["string", "null"]},
                "summary": {"type": ["string", "null"]},
                "skills": {"type": "array", "items": {"type": "string"}},
                "experience": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "company": {"type": "string"},
                            "role": {"type": "string"},
                            "duration": {"type": ["string", "null"]},
                        },
                        "required": ["company", "role"],
                    },
                },
                "education": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "institution": {"type": "string"},
                            "degree": {"type": ["string", "null"]},
                            "year": {"type": ["string", "null"]},
                        },
                        "required": ["institution"],
                    },
                },
            },
            "required": ["full_name", "skills", "experience", "education"],
        },
    },
    "contract": {
        "label": "Contract / Agreement",
        "description": "Extract parties, effective date, term, payment terms, and key obligations.",
        "schema": {
            "type": "object",
            "properties": {
                "contract_title": {"type": ["string", "null"]},
                "parties": {"type": "array", "items": {"type": "string"}},
                "effective_date": {"type": ["string", "null"]},
                "expiration_date": {"type": ["string", "null"]},
                "governing_law": {"type": ["string", "null"]},
                "payment_terms": {"type": ["string", "null"]},
                "termination_clause": {"type": ["string", "null"]},
                "key_obligations": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["parties", "effective_date", "key_obligations"],
        },
    },
    "research_paper": {
        "label": "Research Paper",
        "description": "Extract title, authors, objective, methodology, datasets, and key findings.",
        "schema": {
            "type": "object",
            "properties": {
                "title": {"type": ["string", "null"]},
                "authors": {"type": "array", "items": {"type": "string"}},
                "objective": {"type": ["string", "null"]},
                "methodology": {"type": ["string", "null"]},
                "datasets": {"type": "array", "items": {"type": "string"}},
                "key_findings": {"type": "array", "items": {"type": "string"}},
                "limitations": {"type": ["string", "null"]},
            },
            "required": ["title", "objective", "key_findings"],
        },
    },
    "summary": {
        "label": "Executive Summary",
        "description": "Structured breakdown: main topic, key concepts, comparisons, and takeaways.",
        "schema": {
            "type": "object",
            "properties": {
                "main_topic": {"type": ["string", "null"]},
                "key_concepts": {"type": "array", "items": {"type": "string"}},
                "important_comparisons": {"type": "array", "items": {"type": "string"}},
                "takeaways": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["main_topic", "key_concepts", "important_comparisons", "takeaways"],
        },
    },
}


def build_custom_schema(fields: List[str]) -> Dict[str, Any]:
    """Build a flat JSON Schema from a list of user-supplied field names."""
    props: Dict[str, Any] = {}
    cleaned_fields: List[str] = []
    for raw in fields:
        name = raw.strip().replace(" ", "_")
        if not name:
            continue
        cleaned_fields.append(name)
        props[name] = {"type": ["string", "number", "array", "null"]}
    return {
        "type": "object",
        "properties": props,
        "required": cleaned_fields,
    }


async def extract_structured(
    retriever: HybridRetriever,
    llm: LLMClient,
    schema: Dict[str, Any],
    doc_id: Optional[str] = None,
    instructions: str = "",
) -> Dict[str, Any]:
    """Extract structured JSON from a document (or top retrieved chunks across docs)."""
    chunks: List[RetrievedChunk]
    if doc_id:
        chunks = retriever.get_document_chunks(doc_id)
        # Keep within reasonable context budget for 7B models (~12k chars)
        selected: List[RetrievedChunk] = []
        total_chars = 0
        for c in chunks:
            if total_chars + len(c.text) > 12000 and selected:
                break
            selected.append(c)
            total_chars += len(c.text)
        chunks = selected
    else:
        field_names = " ".join(schema.get("properties", {}).keys())
        chunks = retriever.search(query=f"{instructions} {field_names}".strip(), top_k=8)

    if not chunks:
        raise ValueError("No document content available to extract from.")

    context_text = "\n\n".join(
        f"[{c.filename}, p. {c.page_number}]\n{c.text}" for c in chunks
    )

    system_msg = (
        "You are a precise data extraction engine. "
        "Extract ONLY facts explicitly present in the provided document text. "
        "Use null if a field is missing. Return strictly valid JSON matching the schema."
    )
    user_msg = f"Document content:\n{context_text}"
    if instructions:
        user_msg += f"\n\nAdditional instructions: {instructions}"

    extracted = await llm.chat_json(
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ],
        json_schema=schema,
    )

    return {
        "data": extracted,
        "pages_used": sorted({c.page_number for c in chunks}),
        "filenames": sorted({c.filename for c in chunks}),
    }


def json_to_csv_string(data: Dict[str, Any]) -> str:
    """Convert extracted JSON object into a downloadable CSV string."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Field", "Value"])
    for key, val in data.items():
        if isinstance(val, list):
            if val and isinstance(val[0], dict):
                formatted = " | ".join(
                    ", ".join(f"{k}: {v}" for k, v in item.items()) for item in val
                )
            else:
                formatted = ", ".join(str(x) for x in val)
        elif isinstance(val, dict):
            formatted = ", ".join(f"{k}: {v}" for k, v in val.items())
        else:
            formatted = "" if val is None else str(val)
        writer.writerow([key, formatted])
    return output.getvalue()
