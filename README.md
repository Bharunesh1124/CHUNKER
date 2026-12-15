# CHUNKER

Local, zero-API document RAG and structured extraction engine built on single-file `.gguf` inference, hybrid vector + lexical retrieval, cross-encoder reranking, and automatic CPU OCR.

## Technical Stack

| Layer | Implementation | Execution |
| :--- | :--- | :--- |
| **LLM Runtime** | `llama-cpp-python` (`Qwen2.5-1.5B-Instruct-Q4_K_M.gguf`, `n_ctx=4096`, `n_gpu_layers=0`) | Local CPU, offline |
| **Structured Output** | Grammar-constrained JSON Schema decoding (`response_format={"type": "json_object", "schema": ...}`) | Local CPU, offline |
| **Embeddings** | `sentence-transformers` (`BAAI/bge-small-en-v1.5`, L2-normalized) | Local CPU, offline |
| **Vector Store** | `chromadb` (`PersistentClient`, HNSW cosine space, persisted in `data/vectordb/`) | Local disk |
| **Lexical Search** | `rank-bm25` (`BM25Okapi`) fused with dense results via Reciprocal Rank Fusion (`k=60`) | Local CPU, offline |
| **Reranker** | `cross-encoder/ms-marco-MiniLM-L-6-v2` over top candidate pool | Local CPU, offline |
| **PDF & Table Parser** | `pymupdf` (`fitz` successor) + `pdfplumber` table-to-Markdown conversion | Local CPU, offline |
| **OCR Engine** | `rapidocr-onnxruntime` (auto-triggered when page text `< 30` chars or on image uploads) | Local CPU, offline |
| **API & Server** | `FastAPI` + `Uvicorn` (`127.0.0.1:8000`) | Localhost |

## Pipeline Architecture

1. **Ingestion (`core/parser.py`, `core/chunker.py`):**
   - Computes SHA-256 content-addressed `doc_id` per file.
   - Extracts per-page text with `pymupdf` and structured tables via `pdfplumber` formatted as Markdown tables.
   - Falls back to `rapidocr-onnxruntime` (`200 DPI` rasterization) on scanned/image-only PDF pages and `.png`/`.jpg`/`.webp` inputs.
   - Splits pages into overlapping paragraph-aware chunks (`chunk_size=1200`, `chunk_overlap=200`) retaining `{doc_id, filename, page_number, used_ocr, has_tables}` metadata.
2. **Indexing & Hybrid Retrieval (`core/retriever.py`):**
   - Encodes chunks with `BAAI/bge-small-en-v1.5` and upserts into persistent ChromaDB.
   - At query time, runs dense vector similarity + `BM25Okapi` scoring, merges rankings via RRF (`1 / (60 + rank)`), and reranks candidates with `ms-marco-MiniLM-L-6-v2` down to `top_k=5`.
3. **Local Inference (`core/llm.py`, `core/rag.py`, `core/extractor.py`):**
   - Loads a single portable `.gguf` file from `models/` (`LLM_BACKEND=local_gguf`) with zero external API calls or internet dependency.
   - Enforces inline `[filename, p. X]` grounding for RAG and JSON Schema constraints for structured extraction.
   - Optional `ollama` backend (`colab_llm_server.ipynb`) and Unsloth LoRA-to-GGUF fine-tuning (`colab_finetune_gguf.ipynb`) are included for remote T4 GPU workloads.

## Repository Layout

```text
├── app.py                     # FastAPI endpoints & static asset host
├── core/
│   ├── config.py              # Environment & model path resolution
│   ├── parser.py              # PyMuPDF, pdfplumber, RapidOCR pipeline
│   ├── chunker.py             # Page- and paragraph-aware chunker
│   ├── retriever.py           # ChromaDB + BM25 + RRF + CrossEncoder
│   ├── llm.py                 # llama-cpp-python (.gguf) & Ollama client
│   ├── rag.py                 # Grounded RAG prompt & citation builder
│   └── extractor.py           # JSON Schema presets & CSV serializer
├── static/                    # Frontend assets
├── models/                    # Local .gguf weights (gitignored)
├── data/                      # Uploads & ChromaDB persistence (gitignored)
├── colab_llm_server.ipynb     # Optional Colab T4 Ollama tunnel
├── colab_finetune_gguf.ipynb  # Optional Unsloth LoRA -> GGUF export
├── requirements.txt
└── start.bat
```

## Setup

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu --prefer-binary
copy .env.example .env
```

Place a `.gguf` model in `models/` (default: `models/qwen2.5-1.5b-instruct-q4_k_m.gguf`) and run:

```powershell
.venv\Scripts\uvicorn.exe app:app --host 127.0.0.1 --port 8000
```
