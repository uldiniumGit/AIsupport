from qdrant_client import AsyncQdrantClient, models

from app.services.knowledge_service import KnowledgeChunk


class VectorRepository:
    def __init__(
        self,
        url: str,
        collection_name: str,
        vector_size: int,
        api_key: str | None = None,
    ) -> None:
        self._client = AsyncQdrantClient(url=url, api_key=api_key, timeout=10)
        self._collection_name = collection_name
        self._vector_size = vector_size

    async def ensure_collection(self) -> None:
        if await self._client.collection_exists(self._collection_name):
            info = await self._client.get_collection(self._collection_name)
            vector_config = info.config.params.vectors
            if isinstance(vector_config, dict):
                raise ValueError("Named Qdrant vectors are not supported for this embedding collection")
            if getattr(vector_config, "distance", None) != models.Distance.COSINE:
                raise ValueError("Existing Qdrant collection must use cosine distance")
            if getattr(vector_config, "size", None) != self._vector_size:
                raise ValueError("Existing Qdrant collection has incompatible vector size")
            return

        await self._client.create_collection(
            collection_name=self._collection_name,
            vectors_config=models.VectorParams(
                size=self._vector_size,
                distance=models.Distance.COSINE,
            ),
        )

    async def upsert_chunks(
        self,
        chunks: list[KnowledgeChunk],
        vectors: list[list[float]],
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("Chunk/vector count mismatch")
        if any(len(vector) != self._vector_size for vector in vectors):
            raise ValueError("Embedding dimension does not match Qdrant vector size")
        points = [
            models.PointStruct(
                id=chunk.point_id,
                vector=vector,
                payload={
                    "document_id": chunk.document_id,
                    "source": chunk.source,
                    "section": chunk.section,
                    "text": chunk.text,
                    "chunk_index": chunk.chunk_index,
                    "updated_at": chunk.updated_at,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        if points:
            await self._client.upsert(
                collection_name=self._collection_name,
                points=points,
                wait=True,
            )

    async def replace_document_chunks(
        self,
        document_id: str,
        chunks: list[KnowledgeChunk],
        vectors: list[list[float]],
    ) -> None:
        await self._client.delete(
            collection_name=self._collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchValue(value=document_id),
                        )
                    ]
                )
            ),
            wait=True,
        )
        await self.upsert_chunks(chunks, vectors)

    async def remove_missing_documents(self, document_ids: set[str]) -> None:
        await self._client.delete(
            collection_name=self._collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must_not=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchAny(any=sorted(document_ids)),
                        )
                    ]
                )
            ),
            wait=True,
        )

    async def search(
        self,
        vector: list[float],
        *,
        limit: int,
        score_threshold: float,
    ) -> list[dict[str, object]]:
        if len(vector) != self._vector_size:
            raise ValueError("Query embedding dimension does not match Qdrant vector size")
        response = await self._client.query_points(
            collection_name=self._collection_name,
            query=vector,
            limit=limit,
            score_threshold=score_threshold,
            with_payload=True,
            with_vectors=False,
        )
        return [
            {
                "score": point.score,
                "document_id": (point.payload or {}).get("document_id", ""),
                "source": (point.payload or {}).get("source", ""),
                "section": (point.payload or {}).get("section", ""),
                "text": (point.payload or {}).get("text", ""),
            }
            for point in response.points
            if isinstance((point.payload or {}).get("text"), str)
        ]

    async def close(self) -> None:
        await self._client.close()
