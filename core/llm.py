"""Unified LLM client supporting single-file local GGUF models and optional remote Ollama."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from core.config import settings


class LLMClient:
    """Supports embedded local .gguf (llama-cpp-python) and optional remote Ollama."""

    def __init__(
        self,
        backend: Optional[str] = None,
        local_model_path: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        self.backend = (backend or settings.llm_backend).lower()
        self.local_model_path = Path(local_model_path or settings.local_model_path)
        self.base_url = (base_url or settings.llm_base_url).rstrip("/")
        self.model = model or settings.llm_model
        self._llama = None
        self._llama_lock = asyncio.Lock()

    def _get_llama(self):
        if self._llama is None:
            if not self.local_model_path.exists():
                raise FileNotFoundError(
                    f"Local GGUF model not found at {self.local_model_path}"
                )
            from llama_cpp import Llama

            self._llama = Llama(
                model_path=str(self.local_model_path),
                n_ctx=4096,
                n_gpu_layers=0,  # CPU-only by default to avoid laptop GPU heat
                verbose=False,
            )
        return self._llama

    def update_connection(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        backend: Optional[str] = None,
        local_model_path: Optional[str] = None,
    ) -> None:
        if backend:
            self.backend = backend.strip().lower()
        if local_model_path:
            new_path = Path(local_model_path.strip())
            if new_path != self.local_model_path:
                self.local_model_path = new_path
                self._llama = None
        if base_url:
            self.base_url = base_url.strip().rstrip("/")
            if not backend:
                self.backend = "ollama"
        if model:
            self.model = model.strip()

    async def check_health(self) -> Dict[str, Any]:
        local_ggufs = [p.name for p in sorted(settings.models_dir.glob("*.gguf"))]
        if self.backend == "local_gguf":
            exists = self.local_model_path.exists()
            return {
                "connected": exists,
                "backend": "local_gguf",
                "base_url": "",
                "active_model": self.local_model_path.name,
                "available_models": local_ggufs,
                "error": None if exists else f"Missing GGUF file: {self.local_model_path}",
            }

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                models = [m.get("name") for m in data.get("models", [])]
                return {
                    "connected": True,
                    "backend": "ollama",
                    "base_url": self.base_url,
                    "active_model": self.model,
                    "available_models": models,
                }
        except Exception as exc:
            return {
                "connected": False,
                "backend": "ollama",
                "base_url": self.base_url,
                "active_model": self.model,
                "available_models": [],
                "error": str(exc),
            }

    async def chat(
        self,
        messages: List[Dict[str, Any]],
        json_schema: Optional[Dict[str, Any]] = None,
        temperature: float = 0.1,
    ) -> str:
        if self.backend == "local_gguf":
            return await self._chat_local_gguf(
                messages=messages,
                json_schema=json_schema,
                temperature=temperature,
            )

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if json_schema is not None:
            payload["format"] = json_schema

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data.get("message", {}).get("content", "").strip()

    async def _chat_local_gguf(
        self,
        messages: List[Dict[str, Any]],
        json_schema: Optional[Dict[str, Any]],
        temperature: float,
    ) -> str:
        async with self._llama_lock:
            def _run() -> str:
                llm = self._get_llama()
                kwargs: Dict[str, Any] = {
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": 1024,
                }
                if json_schema is not None:
                    kwargs["response_format"] = {
                        "type": "json_object",
                        "schema": json_schema,
                    }
                out = llm.create_chat_completion(**kwargs)
                return out["choices"][0]["message"]["content"].strip()

            return await asyncio.to_thread(_run)

    async def chat_json(
        self,
        messages: List[Dict[str, Any]],
        json_schema: Dict[str, Any],
    ) -> Dict[str, Any]:
        raw = await self.chat(messages=messages, json_schema=json_schema, temperature=0.0)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end != -1 and end > start:
                return json.loads(raw[start : end + 1])
            raise ValueError(f"Model did not return valid JSON: {raw[:300]}")

    async def analyze_image(
        self,
        image_bytes: bytes,
        prompt: str,
        json_schema: Optional[Dict[str, Any]] = None,
    ) -> str:
        if self.backend == "local_gguf":
            raise ValueError(
                "Direct image/chart vision requires Colab Vision (qwen2.5vl:7b). "
                "For text in images/PDFs, upload them on the left to use built-in CPU OCR."
            )
        b64 = base64.b64encode(image_bytes).decode("utf-8")
        messages = [
            {
                "role": "user",
                "content": prompt,
                "images": [b64],
            }
        ]
        return await self.chat(messages=messages, json_schema=json_schema, temperature=0.1)
