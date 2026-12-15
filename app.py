"""FastAPI backend & static frontend host for the PDF RAG & Extractor system."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.chunker import chunk_pages
from core.config import ROOT_DIR, settings
from core.extractor import (
    PRESET_SCHEMAS,
    build_custom_schema,
    extract_structured,
    json_to_csv_string,
)
from core.llm import LLMClient
from core.parser import parse_file
from core.rag import answer_question
from core.retriever import HybridRetriever

app = FastAPI(title="PDF RAG & Extractor", version="1.0.0")

retriever = HybridRetriever()
llm_client = LLMClient()

STATIC_DIR = ROOT_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)


class ConnectionConfigRequest(BaseModel):
    base_url: Optional[str] = None
    model: Optional[str] = None
    backend: Optional[str] = None
    local_model_path: Optional[str] = None


class AskRequest(BaseModel):
    question: str
    doc_ids: Optional[List[str]] = None
    top_k: int = 5


class ExtractRequest(BaseModel):
    preset: Optional[str] = None
    custom_fields: Optional[List[str]] = None
    doc_id: Optional[str] = None
    instructions: str = ""


class CsvExportRequest(BaseModel):
    data: Dict[str, Any]


class SummarizeRequest(BaseModel):
    doc_ids: Optional[List[str]] = None


@app.get("/")
async def serve_index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    status = await llm_client.check_health()
    return status


@app.post("/api/config")
async def update_config(req: ConnectionConfigRequest):
    llm_client.update_connection(
        base_url=req.base_url,
        model=req.model,
        backend=req.backend,
        local_model_path=req.local_model_path,
    )
    return await llm_client.check_health()


@app.post("/api/ingest")
async def ingest_files(files: List[UploadFile] = File(...)):
    results = []
    for upload in files:
        safe_name = Path(upload.filename or "document.pdf").name
        dest = settings.uploads_dir / safe_name
        with dest.open("wb") as f:
            shutil.copyfileobj(upload.file, f)

        try:
            pages = parse_file(dest)
            chunks = chunk_pages(pages)
            count = retriever.add_chunks(chunks)
            results.append(
                {
                    "filename": safe_name,
                    "doc_id": pages[0].doc_id if pages else safe_name,
                    "page_count": len(pages),
                    "chunk_count": count,
                    "used_ocr": any(p.used_ocr for p in pages),
                    "has_tables": any(p.has_tables for p in pages),
                }
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to parse {safe_name}: {exc}")

    return {"ingested": results}


@app.get("/api/documents")
async def list_documents():
    return {"documents": retriever.list_documents()}


@app.get("/api/documents/{doc_id}/file")
async def get_document_file(doc_id: str):
    docs = {d["doc_id"]: d for d in retriever.list_documents()}
    if doc_id not in docs:
        raise HTTPException(status_code=404, detail="Document not found")
    file_path = settings.uploads_dir / docs[doc_id]["filename"]
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Original file missing on disk")
    return FileResponse(
        file_path,
        filename=file_path.name,
        content_disposition_type="inline",
    )


@app.delete("/api/documents/{doc_id}")
async def delete_document(doc_id: str):
    retriever.delete_document(doc_id)
    return {"deleted": doc_id}


@app.post("/api/ask")
async def ask(req: AskRequest):
    try:
        return await answer_question(
            question=req.question,
            retriever=retriever,
            llm=llm_client,
            doc_ids=req.doc_ids,
            top_k=req.top_k,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}")


@app.get("/api/schemas")
async def get_schemas():
    return {
        "presets": {
            key: {"label": val["label"], "description": val["description"]}
            for key, val in PRESET_SCHEMAS.items()
        }
    }


@app.post("/api/extract")
async def extract(req: ExtractRequest):
    if req.preset and req.preset in PRESET_SCHEMAS:
        schema = PRESET_SCHEMAS[req.preset]["schema"]
    elif req.custom_fields:
        schema = build_custom_schema(req.custom_fields)
    else:
        raise HTTPException(status_code=400, detail="Provide a valid preset or custom_fields.")

    try:
        return await extract_structured(
            retriever=retriever,
            llm=llm_client,
            schema=schema,
            doc_id=req.doc_id,
            instructions=req.instructions,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Extraction failed: {exc}")


@app.post("/api/summarize")
async def summarize_documents(req: SummarizeRequest):
    target_doc_id = req.doc_ids[0] if req.doc_ids and len(req.doc_ids) == 1 else None
    try:
        return await extract_structured(
            retriever=retriever,
            llm=llm_client,
            schema=PRESET_SCHEMAS["summary"]["schema"],
            doc_id=target_doc_id,
            instructions=(
                "Provide a clear, structured executive breakdown of the document: "
                "main_topic, key_concepts, important_comparisons (or contrasts/trade-offs), and takeaways."
            ),
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Summarization failed: {exc}")


@app.post("/api/extract/csv")
async def export_csv(req: CsvExportRequest):
    csv_text = json_to_csv_string(req.data)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=extracted_data.csv"},
    )


@app.post("/api/vision")
async def analyze_image(
    file: UploadFile = File(...),
    prompt: str = "Describe this image or chart in detail and extract any key data or text.",
):
    content = await file.read()
    try:
        answer = await llm_client.analyze_image(image_bytes=content, prompt=prompt)
        return {"filename": file.filename, "analysis": answer}
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Vision request failed (make sure Colab is running qwen2.5vl:7b): {exc}",
        )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
