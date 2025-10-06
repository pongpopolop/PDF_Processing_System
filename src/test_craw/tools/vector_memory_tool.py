from __future__ import annotations

from typing import Any, Dict, List, Optional, Type

import json
import os
from uuid import uuid4

import requests
from crewai.tools import BaseTool
from pydantic import BaseModel, Field


class VectorMemoryArgs(BaseModel):
    action: str = Field(..., description="'upsert' to store, 'query' to retrieve")
    collection: str = Field(..., description="Qdrant collection name")
    text: Optional[str] = Field(None, description="Text to upsert or query")
    metadata: Optional[Dict[str, Any]] = Field(default=None, description="Optional metadata for upsert")
    top_k: int = Field(default=5, description="Number of results to return for query")


class VectorMemoryTool(BaseTool):
    name: str = "vector_memory"
    description: str = (
        "Upsert or query long-term memory in Qdrant. Requires env OLLAMA_EMBEDDING_URL, "
        "OLLAMA_EMBEDDING_MODEL_NAME, QDRANT_URL, and optionally QDRANT_API_KEY."
    )
    args_schema: Type[BaseModel] = VectorMemoryArgs

    def _embed(self, text: str) -> Optional[List[float]]:
        embed_url = os.environ.get("OLLAMA_EMBEDDING_URL")
        embed_model = os.environ.get("OLLAMA_EMBEDDING_MODEL_NAME")
        if not (embed_url and embed_model):
            return None
        # Try multiple payload shapes
        payloads = (
            {"model": embed_model, "prompt": text},
            {"model": embed_model, "input": text},
            {"model": embed_model, "texts": [text]},
        )
        for payload in payloads:
            try:
                r = requests.post(embed_url, json=payload, timeout=60)
                if r.status_code != 200:
                    continue
                data = r.json()
                if isinstance(data, dict):
                    if isinstance(data.get("embedding"), list):
                        return data["embedding"]
                    if isinstance(data.get("vector"), list):
                        return data["vector"]
                    if isinstance(data.get("embeddings"), list):
                        arr = data["embeddings"]
                        if arr and isinstance(arr[0], list):
                            return arr[0]
                    if isinstance(data.get("data"), list) and data["data"]:
                        first = data["data"][0]
                        if isinstance(first, dict) and isinstance(first.get("embedding"), list):
                            return first["embedding"]
            except Exception:
                continue
        return None

    def _qdrant_upsert(self, collection: str, vectors: List[List[float]], payloads: List[Dict[str, Any]]) -> bool:
        qdrant_url = os.environ.get("QDRANT_URL")
        api_key = os.environ.get("QDRANT_API_KEY")
        if not qdrant_url:
            return False
        url = f"{qdrant_url.rstrip('/')}/collections/{collection}/points?wait=true"
        points = []
        for vec, payload in zip(vectors, payloads):
            points.append({"id": str(uuid4()), "vector": vec, "payload": payload})
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["api-key"] = api_key
            headers["Authorization"] = f"Bearer {api_key}"
        resp = requests.put(url, data=json.dumps({"points": points}), headers=headers, timeout=60)
        if resp.status_code >= 400:
            alt = requests.post(url, data=json.dumps({"points": points}), headers=headers, timeout=60)
            return alt.status_code < 400
        return True

    def _qdrant_query(self, collection: str, vector: List[float], top_k: int) -> List[Dict[str, Any]]:
        qdrant_url = os.environ.get("QDRANT_URL")
        api_key = os.environ.get("QDRANT_API_KEY")
        if not qdrant_url:
            return []
        url = f"{qdrant_url.rstrip('/')}/collections/{collection}/points/search"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["api-key"] = api_key
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {"vector": vector, "limit": int(top_k)}
        try:
            r = requests.post(url, data=json.dumps(payload), headers=headers, timeout=60)
            if r.status_code != 200:
                return []
            data = r.json()
            if isinstance(data, dict) and isinstance(data.get("result"), list):
                return data["result"]
        except Exception:
            return []
        return []

    def _run(self, action: str, collection: str, text: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None, top_k: int = 5) -> Dict[str, Any]:
        if action not in {"upsert", "query"}:
            raise ValueError("action must be 'upsert' or 'query'")
        if action == "upsert":
            if not text:
                raise ValueError("text is required for upsert")
            vec = self._embed(text)
            if not vec:
                return {"ok": False, "reason": "embedding_failed"}
            ok = self._qdrant_upsert(collection, [vec], [metadata or {"source": "agent_memory", "text": text}])
            return {"ok": ok}
        # query
        if not text:
            raise ValueError("text is required for query")
        vec = self._embed(text)
        if not vec:
            return {"ok": False, "reason": "embedding_failed", "matches": []}
        matches = self._qdrant_query(collection, vec, top_k)
        return {"ok": True, "matches": matches}










