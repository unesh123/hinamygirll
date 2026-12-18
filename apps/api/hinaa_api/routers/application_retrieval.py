"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_retrieval(_context):
    @_context.app.get("/v1/rag/status")
    @_context.app.get("/api/v1/rag/status")
    async def rag_status() -> dict[str, _legacy.Any]:
        """Returns RAG knowledge base statistics and weighting."""
        if getattr(_context.service, "rag_service", None) is None:
            return {"status": "unavailable", "total_chunks": 0, "total_documents": 0}
        stats = _context.service.rag_service.get_stats()
        return {"status": "success", **stats}

    @_context.app.post("/v1/rag/query")
    @_context.app.post("/api/v1/rag/query")
    async def rag_query(request: _legacy.Request) -> dict[str, _legacy.Any]:
        """Runs hybrid retrieval and MMR reranking against the knowledge base."""
        if getattr(_context.service, "rag_service", None) is None:
            raise _legacy.HinaaError("RAG_NOT_AVAILABLE", "RAG service is not initialized", 503)
        body = await request.json()
        query_text = body.get("query", "").strip()
        top_k = int(body.get("top_k", 4))
        score_threshold = float(body.get("score_threshold", 0.15))
        results = _context.service.rag_service.query(query_text, top_k=top_k, score_threshold=score_threshold)

        formatted = []
        for r in results:
            formatted.append({
                "chunk_id": r.result.chunk.chunk_id,
                "document_id": r.result.chunk.metadata.document_id,
                "source": r.result.chunk.metadata.source,
                "section": r.result.chunk.metadata.section_path,
                "final_score": round(r.final_score, 4),
                "relevance_score": round(r.relevance_score, 4),
                "authority_score": round(r.authority_score, 4),
                "text": r.result.chunk.text,
            })
        return {
            "status": "success",
            "query": query_text,
            "total_matches": len(formatted),
            "results": formatted,
        }

    @_context.app.post("/v1/rag/ingest")
    @_context.app.post("/api/v1/rag/ingest")
    async def rag_ingest_document(request: _legacy.Request) -> dict[str, _legacy.Any]:
        """Ingests a document or markdown text into the active knowledge index."""
        if getattr(_context.service, "rag_service", None) is None:
            raise _legacy.HinaaError("RAG_NOT_AVAILABLE", "RAG service is not initialized", 503)
        body = await request.json()
        content = body.get("content", "").strip()
        doc_id = body.get("document_id") or f"doc_{_legacy.uuid4().hex[:12]}"
        source = body.get("source") or "API Upload"
        author = body.get("author") or "user"
        version = body.get("version") or "1.0"
        visibility = body.get("visibility") or "internal"

        chunks = _context.service.rag_service.ingest_document(
            text=content,
            document_id=doc_id,
            source=source,
            author=author,
            version=version,
            visibility=visibility,
        )
        return {
            "status": "success",
            "document_id": doc_id,
            "chunks_created": len(chunks),
            "total_index_chunks": _context.service.rag_service.total_chunks,
        }

    @_context.app.post("/v1/rag/reindex-specs")
    @_context.app.post("/api/v1/rag/reindex-specs")
    async def rag_reindex_specs() -> dict[str, _legacy.Any]:
        """Re-reads and indexes all `.hina/` repository specs."""
        if getattr(_context.service, "rag_service", None) is None:
            raise _legacy.HinaaError("RAG_NOT_AVAILABLE", "RAG service is not initialized", 503)
        indexed = _context.service.rag_service.index_repository_memory()
        return {
            "status": "success",
            "specs_indexed": indexed,
            "total_index_chunks": _context.service.rag_service.total_chunks,
        }
