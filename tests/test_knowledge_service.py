from pathlib import Path
from uuid import UUID

import pytest

from app.services.knowledge_service import chunk_markdown_file, load_knowledge_chunks


def test_chunk_markdown_preserves_heading_and_metadata(tmp_path: Path) -> None:
    root = tmp_path / "knowledge"
    root.mkdir()
    source = root / "guide.md"
    source.write_text(
        "# Root\n\nIntro text.\n\n## Details\n\nThe section has useful facts.",
        encoding="utf-8",
    )

    chunks = chunk_markdown_file(source, knowledge_root=root, chunk_size=100, overlap=10)

    assert len(chunks) == 2
    assert chunks[0].section == "Root"
    assert chunks[1].section == "Root / Details"
    assert chunks[0].source == "guide.md"
    assert chunks[1].document_id == "guide.md"
    assert chunks[0].chunk_index == 0
    assert chunks[1].chunk_index == 1
    assert "Root / Details" in chunks[1].text
    assert chunks[0].updated_at
    assert chunks[0].point_id == chunks[0].point_id
    assert str(UUID(chunks[0].point_id)) == chunks[0].point_id


def test_long_paragraph_chunks_respect_size_and_repeat_overlap(tmp_path: Path) -> None:
    root = tmp_path / "knowledge"
    root.mkdir()
    source = root / "long.md"
    source.write_text("# Heading\n\n" + " ".join(f"word{i}" for i in range(50)), encoding="utf-8")

    chunks = chunk_markdown_file(source, knowledge_root=root, chunk_size=70, overlap=12)

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 70 for chunk in chunks)
    first_words = set(chunks[0].text.split())
    second_words = set(chunks[1].text.split())
    assert len(first_words & second_words) >= 1


def test_load_knowledge_chunks_rejects_missing_or_empty_directory(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_knowledge_chunks(tmp_path / "missing", chunk_size=100, overlap=10)

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="No Markdown documents"):
        load_knowledge_chunks(empty, chunk_size=100, overlap=10)


def test_chunking_rejects_overlap_not_smaller_than_chunk_size(tmp_path: Path) -> None:
    source = tmp_path / "doc.md"
    source.write_text("# Heading\n\nText", encoding="utf-8")

    with pytest.raises(ValueError, match="overlap must be smaller"):
        chunk_markdown_file(source, knowledge_root=tmp_path, chunk_size=50, overlap=50)


def test_empty_markdown_file_produces_no_chunks(tmp_path: Path) -> None:
    source = tmp_path / "empty.md"
    source.write_text("  \n", encoding="utf-8")

    assert chunk_markdown_file(source, knowledge_root=tmp_path, chunk_size=100, overlap=10) == []


def test_current_service_knowledge_chunks_keep_within_configured_size() -> None:
    repository_root = Path(__file__).resolve().parents[1]
    knowledge_root = repository_root / "knowledge" / "demo"
    chunks = load_knowledge_chunks(knowledge_root, chunk_size=800, overlap=100)

    assert len(chunks) > 0
    assert all(len(chunk.text) <= 800 for chunk in chunks)
    assert {chunk.source for chunk in chunks} == {
        "company.md",
        "faq.md",
        "pricing.md",
        "business_scenarios.md",
        "consultation.md",
        "services.md",
    }
