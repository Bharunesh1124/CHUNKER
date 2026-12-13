# CHUNKER — Offline PDF RAG & Structured Extractor

A 100% offline, privacy-first **PDF RAG & Structured Data Extractor** with hybrid search (ChromaDB + BM25 + Cross-Encoder reranking), automatic CPU OCR, and single-file `.gguf` local LLM inference.

## Features
- **Hybrid RAG Q&A:** Combines semantic vector search (`BAAI/bge-small-en-v1.5` in ChromaDB), keyword search (`rank_bm25`), and `ms-marco-MiniLM-L-6-v2` reranking for grounded, bullet-point answers with `[filename, p. X]` citations.
- **Structured Extractor:** Extracts strict JSON and downloadable CSV using built-in presets (*Invoice / Receipt*, *Resume / CV*, *Contract*, *Research Paper*) or *Custom Fields*.
- **Automatic CPU OCR:** Layout-aware PDF parsing (`pymupdf` + `pdfplumber` tables) with automatic `rapidocr-onnxruntime` fallback for scanned pages and images.
- **Zero-API Local Inference:** Runs a single portable `.gguf` model (`Qwen2.5-1.5B-Instruct`) on CPU via `llama-cpp-python` — no external API keys or GPU heat.
- **Optional Google Colab Notebooks:** Includes [colab_llm_server.ipynb](colab_llm_server.ipynb) (for 7B / Vision models on a free T4 GPU) and [colab_finetune_gguf.ipynb](colab_finetune_gguf.ipynb) (for LoRA fine-tuning & exporting a custom `.gguf`).

## Quick Start
1. Create a virtual environment and install dependencies:
   ```powershell
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   .venv\Scripts\pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu --prefer-binary
   ```
2. Place a `.gguf` model in `models/` (e.g., `models/qwen2.5-1.5b-instruct-q4_k_m.gguf`) and copy `.env.example` to `.env`.
3. Double-click `start.bat` (or run `.venv\Scripts\uvicorn.exe app:app --host 127.0.0.1 --port 8000`) and open `http://127.0.0.1:8000`.
