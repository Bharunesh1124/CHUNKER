"""Hybrid retriever combining ChromaDB vector search, BM25 keyword search, and optional reranking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional

import chromadb
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder, SentenceTransformer

from core.chunker import TextChunk
from core.config import settings


def _tokenize(text: str) -> List[str]:
    return re.findall(r"\w+", text.lower())


@dataclass
class RetrievedChunk:
    chunk_id: str
    doc_id: str
    filename: str
    page_number: int
    text: str
    score: float
    used_ocr: bool = False
    has_tables: bool = False


class HybridRetriever:
    """Manages local vector + keyword indexing and hybrid retrieval on CPU."""

    def __init__(self) -> None:
        self._client = chromadb.PersistentClient(path=str(settings.vectordb_dir))
        self._collection = self._client.get_or_create_collection(
            name="pdf_chunks",
            metadata={"hnsw:space": "cosine"},
        )
        self._embedder: Optional[SentenceTransformer] = None
        self._reranker: Optional[CrossEncoder] = None

    def _get_embedder(self) -> SentenceTransformer:
        if self._embedder is None:
            self._embedder = SentenceTransformer(settings.embed_model, device="cpu")
        return self._embedder

    def _get_reranker(self) -> Optional[CrossEncoder]:
        if not settings.use_reranker:
            return None
        if self._reranker is None:
            self._reranker = CrossEncoder(settings.reranker_model, device="cpu")
        return self._reranker

    def add_chunks(self, chunks: List[TextChunk]) -> int:
        if not chunks:
            return 0
        embedder = self._get_embedder()
        texts = [c.text for c in chunks]
        embeddings = embedder.encode(texts, normalize_embeddings=True).tolist()

        self._collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=texts,
            embeddings=embeddings,
            metadatas=[
                {
                    "doc_id": c.doc_id,
                    "filename": c.filename,
                    "page_number": c.page_number,
                    "chunk_index": c.chunk_index,
                    "used_ocr": c.used_ocr,
                    "has_tables": c.has_tables,
                }
                for c in chunks
            ],
        )
        return len(chunks)

    def list_documents(self) -> List[Dict]:
        data = self._collection.get(include=["metadatas"])
        docs: Dict[str, Dict] = {}
        for meta in data.get("metadatas") or []:
            doc_id = meta["doc_id"]
            if doc_id not in docs:
                docs[doc_id] = {
                    "doc_id": doc_id,
                    "filename": meta["filename"],
                    "chunk_count": 0,
                    "pages": set(),
                    "used_ocr": False,
                }
            docs[doc_id]["chunk_count"] += 1
            docs[doc_id]["pages"].add(meta["page_number"])
            if meta.get("used_ocr"):
                docs[doc_id]["used_ocr"] = True

        return [
            {
                "doc_id": d["doc_id"],
                "filename": d["filename"],
                "chunk_count": d["chunk_count"],
                "page_count": len(d["pages"]),
                "used_ocr": d["used_ocr"],
            }
            for d in docs.values()
        ]

    def get_document_chunks(self, doc_id: str) -> List[RetrievedChunk]:
        res = self._collection.get(where={"doc_id": doc_id}, include=["documents", "metadatas"])
        items: List[tuple[int, int, RetrievedChunk]] = []
        for cid, text, meta in zip(
            res.get("ids") or [],
            res.get("documents") or [],
            res.get("metadatas") or [],
        ):
            items.append(
                (
                    meta["page_number"],
                    meta.get("chunk_index", 0),
                    RetrievedChunk(
                        chunk_id=cid,
                        doc_id=meta["doc_id"],
                        filename=meta["filename"],
                        page_number=meta["page_number"],
                        text=text,
                        score=1.0,
                        used_ocr=bool(meta.get("used_ocr", False)),
                        has_tables=bool(meta.get("has_tables", False)),
                    ),
                )
            )
        items.sort(key=lambda x: (x[0], x[1]))
        return [item[2] for item in items]

    def delete_document(self, doc_id: str) -> None:
        self._collection.delete(where={"doc_id": doc_id})

    def search(
        self,
        query: str,
        top_k: int = 5,
        doc_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        where_filter = {"doc_id": {"$in": doc_ids}} if doc_ids else None
        total = self._collection.count()
        if total == 0:
            return []

        candidate_k = min(max(top_k * 3, 12), total)
        embedder = self._get_embedder()
        q_emb = embedder.encode([query], normalize_embeddings=True).tolist()

        vec_res = self._collection.query(
            query_embeddings=q_emb,
            n_results=candidate_k,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        rrf_scores: Dict[str, float] = {}
        chunk_map: Dict[str, RetrievedChunk] = {}
        k_rrf = 60.0

        vec_ids = (vec_res.get("ids") or [[]])[0]
        vec_docs = (vec_res.get("documents") or [[]])[0]
        vec_metas = (vec_res.get("metadatas") or [[]])[0]
        for rank, (cid, text, meta) in enumerate(zip(vec_ids, vec_docs, vec_metas)):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k_rrf + rank + 1)
            chunk_map[cid] = RetrievedChunk(
                chunk_id=cid,
                doc_id=meta["doc_id"],
                filename=meta["filename"],
                page_number=meta["page_number"],
                text=text,
                score=0.0,
                used_ocr=bool(meta.get("used_ocr", False)),
                has_tables=bool(meta.get("has_tables", False)),
            )

        # BM25 keyword search over the candidate pool (or filtered collection)
        all_res = self._collection.get(where=where_filter, include=["documents", "metadatas"])
        all_ids = all_res.get("ids") or []
        all_docs = all_res.get("documents") or []
        all_metas = all_res.get("metadatas") or []

        if all_docs:
            tokenized_corpus = [_tokenize(d) for d in all_docs]
            bm25 = BM25Okapi(tokenized_corpus)
            q_tokens = _tokenize(query)
            bm25_scores = bm25.get_scores(q_tokens)
            top_bm25_idx = sorted(
                range(len(bm25_scores)), key=lambda i: bm25_scores[i], reverse=True
            )[:candidate_k]

            for rank, idx in enumerate(top_bm25_idx):
                if bm25_scores[idx] <= 0:
                    continue
                cid = all_ids[idx]
                meta = all_metas[idx]
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k_rrf + rank + 1)
                if cid not in chunk_map:
                    chunk_map[cid] = RetrievedChunk(
                        chunk_id=cid,
                        doc_id=meta["doc_id"],
                        filename=meta["filename"],
                        page_number=meta["page_number"],
                        text=all_docs[idx],
                        score=0.0,
                        used_ocr=bool(meta.get("used_ocr", False)),
                        has_tables=bool(meta.get("has_tables", False)),
                    )

        ranked = sorted(
            chunk_map.values(),
            key=lambda c: rrf_scores.get(c.chunk_id, 0.0),
            reverse=True,
        )[:candidate_k]

        for c in ranked:
            c.score = round(rrf_scores.get(c.chunk_id, 0.0), 4)

        # Optional tiny cross-encoder reranking for higher precision on small LLMs
        reranker = self._get_reranker()
        if reranker and len(ranked) > 1:
            pairs = [(query, c.text) for c in ranked]
            ce_scores = reranker.predict(pairs)
            for c, s in zip(ranked, ce_scores):
                c.score = round(float(s), 4)
            ranked.sort(key=lambda c: c.score, reverse=True)

        return ranked[:top_k]
