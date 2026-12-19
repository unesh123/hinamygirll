"""Versioned multilingual embeddings. Loading never downloads or executes remote code."""
from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
import time
import os
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from ..rag.retrieval import _deterministic_embedding

logger = logging.getLogger("hinaa.memory.embeddings")
REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
MODEL_SHA256 = "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"
TOKENIZER_SHA256 = "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"  # gitleaks:allow public tokenizer file checksum
MODEL_ID = "multilingual-e5-small:" + REVISION + ":int8:mean384:v1"
DEFAULT_DIRECTORY = Path.home() / ".cache/hinaa/embeddings" / ("e5-small-" + REVISION)
HASH_ID = "word-hash:128:v1"


class EmbeddingProvider(Protocol):
    identity: str
    def encode(self, text: str, *, query: bool = False) -> list[float]: ...


def normalized(vector):
    values = [float(v) for v in vector]
    if not values or len(values) > 8192 or not all(math.isfinite(v) for v in values):
        raise ValueError("Embedding contains invalid values or dimensions")
    norm = math.sqrt(sum(v * v for v in values))
    return [v / norm for v in values] if norm else values


class HashEmbedding:
    identity = HASH_ID
    def encode(self, text, *, query=False):
        return normalized(_deterministic_embedding(text, 128))


class LocalEmbedding:
    identity = MODEL_ID

    def __init__(self, directory=DEFAULT_DIRECTORY):
        self.directory = Path(directory)
        self._session = None
        self._lock = threading.RLock()

    def _load(self):
        if self._session is not None:
            return
        import onnxruntime as ort
        from tokenizers import Tokenizer
        model = self.directory / "model_quantized.onnx"
        tokenizer = self.directory / "tokenizer.json"
        if not model.is_file() or not tokenizer.is_file():
            raise FileNotFoundError("Run scripts/prepare_memory_embeddings.py --download")
        for path, digest in ((model, MODEL_SHA256), (tokenizer, TOKENIZER_SHA256)):
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("Local embedding asset checksum mismatch")
        self._tokenizer = Tokenizer.from_file(str(tokenizer))
        self._tokenizer.enable_truncation(max_length=512)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])

    def encode(self, text, *, query=False):
        import numpy as np
        with self._lock:
            self._load()
            tokens = self._tokenizer.encode(("query: " if query else "passage: ") + text[:16000])
            values = {
                "input_ids": np.asarray([tokens.ids], dtype=np.int64),
                "attention_mask": np.asarray([tokens.attention_mask], dtype=np.int64),
                "token_type_ids": np.asarray([tokens.type_ids], dtype=np.int64),
            }
            inputs = {item.name: values[item.name] for item in self._session.get_inputs()}
            output = self._session.run(None, inputs)[0]
            mask = values["attention_mask"][..., None].astype(np.float32)
            pooled = (output * mask).sum(axis=1) / mask.sum(axis=1).clip(min=1)
            return normalized(pooled[0].tolist())


class HostedEmbedding:
    def __init__(self, url, key, model):
        from urllib.parse import urlsplit
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.username or parts.password:
            raise ValueError("Hosted embedding URL must be HTTPS without embedded credentials")
        self.url, self.key, self.model = url.rstrip("/"), key, model
        endpoint = hashlib.sha256(self.url.encode()).hexdigest()[:16]
        self.identity = "hosted:" + endpoint + ":" + model

    def encode(self, text, *, query=False):
        import httpx
        if not self.key or not self.model:
            raise ValueError("Hosted memory embeddings require an explicit key and model")
        # Opt-in only. No automatic switch to another hosted provider/model.
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            response = client.post(self.url + "/embeddings", headers={"Authorization": "Bearer " + self.key},
                                   json={"model": self.model, "input": text[:16000]})
            response.raise_for_status()
            return normalized(response.json()["data"][0]["embedding"])


class Embeddings:
    """Persist the actual vector-space identity; never compare incompatible vectors."""
    def __init__(self, provider):
        self.provider = provider
        self.fallback = HashEmbedding()
        self.degraded = provider.identity == HASH_ID
        self.last_model = HASH_ID if self.degraded else None
        self._warned = False
        self._retry_after = 0.0

    def encode(self, text, *, query=False):
        try:
            if time.monotonic() < self._retry_after:
                raise RuntimeError("Embedding provider cooling down")
            vector = self.provider.encode(text, query=query)
            self.degraded = self.provider.identity == HASH_ID
            self.last_model = self.provider.identity
            return {"model": self.provider.identity, "dimensions": len(vector), "vector": vector}
        except Exception as error:
            self.degraded = True
            self.last_model = HASH_ID
            if time.monotonic() >= self._retry_after:
                self._retry_after = time.monotonic() + 60
            if not self._warned:
                self._warned = True
                # Exception type only: hosted diagnostics can contain input or credentials.
                logger.warning("MEMORY_EMBEDDING_FALLBACK: %s unavailable (%s); using %s. Run prepare_memory_embeddings.py; semantic quality is degraded.",
                               self.provider.identity, type(error).__name__, HASH_ID)
            vector = self.fallback.encode(text, query=query)
            return {"model": HASH_ID, "dimensions": len(vector), "vector": vector}

    @staticmethod
    def read(raw):
        try:
            value = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(value, list) and len(value) == 128:
                return {"model": HASH_ID, "dimensions": len(value), "vector": normalized(value)}
            if isinstance(value, dict) and isinstance(value.get("model"), str):
                vector = normalized(value["vector"])
                if value.get("dimensions") == len(vector):
                    return {**value, "vector": vector}
        except (ValueError, TypeError, KeyError):
            pass
        return None


@lru_cache(maxsize=2)
def _local(directory):
    return LocalEmbedding(directory)


def make_embeddings(settings=None):
    provider = getattr(settings, "memory_embedding_provider", None) or os.environ.get("HINAA_MEMORY_EMBEDDING_PROVIDER", "local")
    if provider == "hash":
        logger.warning("MEMORY_EMBEDDING_FALLBACK: hash explicitly configured; semantic embeddings disabled")
        return Embeddings(HashEmbedding())
    if provider == "hosted":
        key = getattr(settings, "memory_embedding_api_key", None)
        key = key.get_secret_value() if hasattr(key, "get_secret_value") else key
        return Embeddings(HostedEmbedding(settings.memory_embedding_base_url, key or "", settings.memory_embedding_model))
    directory = getattr(settings, "memory_embedding_directory", None) or DEFAULT_DIRECTORY
    return Embeddings(_local(str(directory)))
