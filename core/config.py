"""Runtime configuration for the local PDF RAG & Extractor system."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _default_gguf_path() -> str:
    env_path = os.getenv("LOCAL_MODEL_PATH", "").strip()
    if env_path:
        return env_path
    models_dir = ROOT_DIR / "models"
    if models_dir.exists():
        ggufs = sorted(models_dir.glob("*.gguf"))
        if ggufs:
            return str(ggufs[0])
    return str(models_dir / "qwen2.5-1.5b-instruct-q4_k_m.gguf")


@dataclass
class Settings:
    llm_backend: str = field(
        default_factory=lambda: os.getenv("LLM_BACKEND", "local_gguf").strip().lower()
    )
    local_model_path: str = field(default_factory=_default_gguf_path)
    llm_base_url: str = field(
        default_factory=lambda: os.getenv("LLM_BASE_URL", "http://localhost:11434").rstrip("/")
    )
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "qwen2.5:7b"))
    embed_model: str = field(
        default_factory=lambda: os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
    )
    reranker_model: str = field(
        default_factory=lambda: os.getenv(
            "RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"
        )
    )
    use_reranker: bool = field(
        default_factory=lambda: os.getenv("USE_RERANKER", "true").lower() == "true"
    )
    models_dir: Path = field(default_factory=lambda: ROOT_DIR / "models")
    data_dir: Path = field(default_factory=lambda: ROOT_DIR / "data")
    uploads_dir: Path = field(default_factory=lambda: ROOT_DIR / "data" / "uploads")
    vectordb_dir: Path = field(default_factory=lambda: ROOT_DIR / "data" / "vectordb")
    exports_dir: Path = field(default_factory=lambda: ROOT_DIR / "data" / "exports")

    def ensure_dirs(self) -> None:
        for path in (
            self.models_dir,
            self.data_dir,
            self.uploads_dir,
            self.vectordb_dir,
            self.exports_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()
