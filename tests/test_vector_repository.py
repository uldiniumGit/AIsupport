import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from qdrant_client.http import models

from app.repositories.vector_repository import VectorRepository
from app.services.knowledge_service import KnowledgeChunk


def make_chunk(index: int = 0) -> KnowledgeChunk:
    return KnowledgeChunk(
        document_id="faq.md",
        source="faq.md",
        section="FAQ / Price",
        text="FAQ / Price\nFrom $500",
        chunk_index=index,
        updated_at="2026-10-30T00:00:00+00:00",
    )


def make_repository(client: AsyncMock) -> VectorRepository:
    repository = VectorRepository("http://qdrant", "test_collection", 2)
    repository._client = client
    return repository


def test_ensure_collection_creates_cosine_vectors() -> None:
    client = AsyncMock()
    client.collection_exists = AsyncMock(return_value=False)
    repository = make_repository(client)

    asyncio.run(repository.ensure_collection())

    params = client.create_collection.await_args.kwargs
    assert params["collection_name"] == "test_collection"
    assert params["vectors_config"].size == 2
    assert params["vectors_config"].distance == models.Distance.COSINE


@pytest.mark.parametrize(
    ("size", "distance"),
    [(3, models.Distance.COSINE), (2, models.Distance.DOT)],
)
def test_ensure_collection_rejects_incompatible_collection(size, distance) -> None:
    client = AsyncMock()
    client.collection_exists = AsyncMock(return_value=True)
    client.get_collection = AsyncMock(
        return_value=SimpleNamespace(
            config=SimpleNamespace(
                params=SimpleNamespace(vectors=models.VectorParams(size=size, distance=distance))
            )
        )
    )
    repository = make_repository(client)

    with pytest.raises(ValueError):
        asyncio.run(repository.ensure_collection())


def test_upsert_stores_chunk_payload_with_stable_id() -> None:
    client = AsyncMock()
    repository = make_repository(client)
    chunk = make_chunk()

    asyncio.run(repository.upsert_chunks([chunk], [[0.1, 0.2]]))

    point = client.upsert.await_args.kwargs["points"][0]
    assert point.id == chunk.point_id
    assert point.vector == [0.1, 0.2]
    assert point.payload == {
        "document_id": "faq.md",
        "source": "faq.md",
        "section": "FAQ / Price",
        "text": "FAQ / Price\nFrom $500",
        "chunk_index": 0,
        "updated_at": "2026-10-30T00:00:00+00:00",
    }


def test_upsert_rejects_wrong_dimension_and_count() -> None:
    repository = make_repository(AsyncMock())

    with pytest.raises(ValueError, match="dimension"):
        asyncio.run(repository.upsert_chunks([make_chunk()], [[0.1]]))
    with pytest.raises(ValueError, match="count mismatch"):
        asyncio.run(repository.upsert_chunks([make_chunk()], []))


def test_replace_document_deletes_existing_points_before_upsert() -> None:
    client = AsyncMock()
    repository = make_repository(client)

    asyncio.run(repository.replace_document_chunks("faq.md", [make_chunk()], [[0.1, 0.2]]))

    client.delete.assert_awaited_once()
    client.upsert.assert_awaited_once()


def test_remove_missing_documents_selects_only_unknown_document_ids() -> None:
    client = AsyncMock()
    repository = make_repository(client)

    asyncio.run(repository.remove_missing_documents({"faq.md", "company.md"}))

    selector = client.delete.await_args.kwargs["points_selector"]
    condition = selector.filter.must_not[0]
    assert condition.key == "document_id"
    assert condition.match.any == ["company.md", "faq.md"]
