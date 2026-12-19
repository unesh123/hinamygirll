"""Non-secret memory runtime truth from the encoder actually used."""

from .embeddings import HASH_ID


def memory_runtime(settings, memory):
    encoder = getattr(memory, "embeddings", None)
    active = getattr(encoder, "last_model", None) if encoder else None
    degraded = bool(encoder and (getattr(encoder, "degraded", False) or active == HASH_ID))
    provider = (
        "hash"
        if active == HASH_ID
        else "hosted"
        if active and active.startswith("hosted:")
        else "local"
        if active
        else None
    )
    return {
        "enabled": memory is not None,
        "extractionEnabled": bool(memory and settings.memory_llm_extraction_enabled),
        "requestedProvider": settings.memory_embedding_provider,
        "requestedModel": getattr(getattr(encoder, "provider", None), "identity", None),
        "activeProvider": provider,
        "activeModel": active,
        "degraded": degraded,
        "status": "disabled"
        if not memory
        else "degraded"
        if degraded
        else "ready"
        if active
        else "initializing",
        "message": "Basic keyword memory is active; semantic embeddings are unavailable."
        if degraded
        else "Semantic memory is active."
        if active
        else "Memory is disabled."
        if not memory
        else "Checking the embedding model.",
    }
