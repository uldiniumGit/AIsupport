import argparse
import asyncio
import logging
import re
from collections import defaultdict
from pathlib import Path

from app.config import get_settings
from app.repositories.vector_repository import VectorRepository
from app.services.knowledge_service import KnowledgeChunk, load_knowledge_chunks
from app.services.openrouter_service import OpenRouterService


logger = logging.getLogger("ai_support.index_knowledge")


async def index_knowledge(knowledge_dir: Path | None = None) -> int:
    settings = get_settings()
    if not settings.openrouter_api_key.get_secret_value():
        raise RuntimeError("OPENROUTER_API_KEY must be configured before indexing")

    root = knowledge_dir or Path(settings.knowledge_dir)
    chunks = load_knowledge_chunks(
        root,
        chunk_size=settings.chunk_size,
        overlap=settings.chunk_overlap,
    )
    openrouter = OpenRouterService(
        settings.openrouter_api_key,
        settings.openrouter_embedding_model,
        timeout_seconds=settings.openrouter_timeout_seconds,
        http_referer=settings.openrouter_http_referer,
        app_title=settings.openrouter_app_title,
    )
    qdrant = VectorRepository(
        settings.qdrant_url,
        settings.qdrant_collection,
        settings.qdrant_vector_size,
        settings.qdrant_api_key.get_secret_value() or None,
    )

    chunks_by_document: dict[str, list[KnowledgeChunk]] = defaultdict(list)
    for chunk in chunks:
        chunks_by_document[chunk.document_id].append(chunk)

    try:
        await qdrant.ensure_collection()
        indexed = 0
        batch_size = 32
        for document_id, document_chunks in chunks_by_document.items():
            # Replace each document only after embeddings for all its chunks validate.
            vectors: list[list[float]] = []
            for start in range(0, len(document_chunks), batch_size):
                batch = document_chunks[start : start + batch_size]
                batch_vectors = await openrouter.create_embeddings([chunk.text for chunk in batch])
                if any(len(vector) != settings.qdrant_vector_size for vector in batch_vectors):
                    raise ValueError(
                        "Embedding size differs from QDRANT_VECTOR_SIZE; verify the model and collection settings"
                    )
                vectors.extend(batch_vectors)
            await qdrant.replace_document_chunks(document_id, document_chunks, vectors)
            indexed += len(document_chunks)
            logger.info("Indexed %d chunks from %s", len(document_chunks), document_id)
        await qdrant.remove_missing_documents(set(chunks_by_document))
        return indexed
    finally:
        await qdrant.close()
        await openrouter.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Index Markdown knowledge into Qdrant")
    parser.add_argument("--knowledge-dir", type=Path, help="Override KNOWLEDGE_DIR")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        indexed = asyncio.run(index_knowledge(args.knowledge_dir))
    except Exception as exc:
        logger.error("Indexing failed: %s", type(exc).__name__)
        raise SystemExit(1) from exc
    logger.info("Index complete: %d chunks", indexed)


if __name__ == "__main__":
    main()
