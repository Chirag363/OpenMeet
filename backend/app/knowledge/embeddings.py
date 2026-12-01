import math

import httpx


EMBEDDING_MODEL = "text-embedding-3-small"


async def embed(client: httpx.AsyncClient, key: str, texts: list[str]) -> list[list[float]]:
    result = await client.post(
        "https://api.openai.com/v1/embeddings",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": EMBEDDING_MODEL, "input": texts, "dimensions": 1536},
        timeout=25,
    )
    result.raise_for_status()
    values = sorted(result.json()["data"], key=lambda item: item["index"])
    if [item["index"] for item in values] != list(range(len(texts))):
        raise ValueError("Embedding service returned incomplete results")
    vectors = [item["embedding"] for item in values]
    if any(len(vector) != 1536 or any(not math.isfinite(value) for value in vector) for vector in vectors):
        raise ValueError("Unexpected embedding dimensions")
    return vectors
