import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True, slots=True)
class KnowledgeChunk:
    document_id: str
    source: str
    section: str
    text: str
    chunk_index: int
    updated_at: str

    @property
    def point_id(self) -> str:
        return hashlib.sha256(
            f"{self.document_id}:{self.chunk_index}".encode("utf-8")
        ).hexdigest()


def _split_long_paragraph(text: str, chunk_size: int, overlap: int) -> list[str]:
    words = text.split()
    chunks: list[str] = []
    start = 0
    while start < len(words):
        end = start
        current_length = 0
        while end < len(words):
            word_length = len(words[end])
            added_length = word_length if end == start else word_length + 1
            if current_length + added_length > chunk_size and end > start:
                break
            current_length += added_length
            end += 1
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        next_start = end
        overlap_length = 0
        while next_start > start and overlap_length < overlap:
            next_start -= 1
            overlap_length += len(words[next_start]) + (1 if overlap_length else 0)
        start = max(start + 1, next_start)
    return chunks


def chunk_markdown_file(
    path: Path,
    *,
    knowledge_root: Path,
    chunk_size: int,
    overlap: int,
) -> list[KnowledgeChunk]:
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")
    content = path.read_text(encoding="utf-8-sig")
    relative_source = path.relative_to(knowledge_root).as_posix()
    document_id = relative_source
    updated_at = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()
    if not content.strip():
        return []
    sections: list[tuple[str, list[str]]] = []
    headings: list[str] = []
    paragraphs: list[str] = []

    def flush_section() -> None:
        if paragraphs:
            sections.append((" / ".join(headings) or path.stem, paragraphs.copy()))
            paragraphs.clear()

    for line in content.splitlines():
        heading_match = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading_match:
            flush_section()
            level = len(heading_match.group(1))
            headings[:] = headings[: level - 1]
            headings.append(heading_match.group(2).strip())
        elif line.strip():
            paragraphs.append(line.strip())
        else:
            flush_section()
    flush_section()

    chunks: list[KnowledgeChunk] = []
    for section, section_paragraphs in sections:
        section_prefix = f"{section}\n"
        target_size = max(1, chunk_size - len(section_prefix))
        pieces: list[str] = []
        current = ""
        for paragraph in section_paragraphs:
            if len(paragraph) > target_size:
                if current:
                    pieces.append(current)
                    current = ""
                pieces.extend(_split_long_paragraph(paragraph, target_size, overlap))
                continue
            candidate = f"{current}\n\n{paragraph}" if current else paragraph
            if len(candidate) > target_size and current:
                pieces.append(current)
                current = paragraph
            else:
                current = candidate
        if current:
            pieces.append(current)
        for piece in pieces:
            chunks.append(
                KnowledgeChunk(
                    document_id=document_id,
                    source=relative_source,
                    section=section,
                    text=f"{section_prefix}{piece}",
                    chunk_index=len(chunks),
                    updated_at=updated_at,
                )
            )
    return chunks


def load_knowledge_chunks(
    knowledge_root: Path,
    *,
    chunk_size: int,
    overlap: int,
) -> list[KnowledgeChunk]:
    if not knowledge_root.is_dir():
        raise FileNotFoundError(f"Knowledge directory does not exist: {knowledge_root}")
    paths = sorted(knowledge_root.rglob("*.md"))
    if not paths:
        raise ValueError(f"No Markdown documents found in {knowledge_root}")
    return [
        chunk
        for path in paths
        for chunk in chunk_markdown_file(
            path,
            knowledge_root=knowledge_root,
            chunk_size=chunk_size,
            overlap=overlap,
        )
    ]
