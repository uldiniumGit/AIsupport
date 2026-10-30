import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.config import Settings
from scripts.index_knowledge import index_knowledge


def test_index_rejects_empty_knowledge_before_initializing_clients(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        openrouter_api_key="test-key",
    )
    with (
        patch("scripts.index_knowledge.get_settings", return_value=settings),
        patch("scripts.index_knowledge.VectorRepository") as qdrant_class,
    ):
        with pytest.raises(ValueError, match="No Markdown documents"):
            asyncio.run(index_knowledge(tmp_path))
    qdrant_class.assert_not_called()


def test_index_requires_openrouter_key_before_loading_documents(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, openrouter_api_key="")
    with (
        patch("scripts.index_knowledge.get_settings", return_value=settings),
        patch("scripts.index_knowledge.load_knowledge_chunks") as load,
    ):
        with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
            asyncio.run(index_knowledge(tmp_path))
    load.assert_not_called()


def test_index_embeds_and_replaces_chunks_then_closes_clients(tmp_path: Path) -> None:
    (tmp_path / "faq.md").write_text("# FAQ\n\nA question and answer.", encoding="utf-8")
    settings = Settings(
        _env_file=None,
        openrouter_api_key="test-key",
        openrouter_embedding_model="openai/text-embedding-3-small",
        qdrant_collection="ai_support_demo_openai_text_embedding_3_small",
    )
    qdrant = AsyncMock()
    qdrant.remove_missing_documents = AsyncMock()
    openrouter = AsyncMock()
    openrouter.create_embeddings = AsyncMock(return_value=[[0.1] * settings.qdrant_vector_size])

    with (
        patch("scripts.index_knowledge.get_settings", return_value=settings),
        patch("scripts.index_knowledge.VectorRepository", return_value=qdrant),
        patch("scripts.index_knowledge.OpenRouterService", return_value=openrouter),
    ):
        indexed = asyncio.run(index_knowledge(tmp_path))

    assert indexed == 1
    qdrant.ensure_collection.assert_awaited_once()
    qdrant.replace_document_chunks.assert_awaited_once()
    qdrant.remove_missing_documents.assert_awaited_once_with({"faq.md"})
    qdrant.close.assert_awaited_once()
    openrouter.aclose.assert_awaited_once()
