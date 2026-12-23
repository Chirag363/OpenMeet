import math

import httpx

from openmeet_api.core.ai import Endpoint


DIMENSIONS = 1536  # Matches document_chunks.embedding. Vectors from different models are never compared.


async def embed(
    client: httpx.AsyncClient, endpoint: Endpoint, texts: list[str], *, query: bool = False,
) -> list[list[float]]:
    if endpoint.provider == "gemini":
        vectors = await _gemini(client, endpoint, texts, query)
    else:
        vectors = await _openai(client, endpoint, texts)
    if len(vectors) != len(texts):
        raise ValueError("Embedding service returned incomplete results")
    if any(len(vector) != DIMENSIONS or any(not math.isfinite(value) for value in vector) for vector in vectors):
        raise ValueError("Unexpected embedding dimensions")
    return vectors


async def _openai(client: httpx.AsyncClient, endpoint: Endpoint, texts: list[str]) -> list[list[float]]:
    result = await client.post(
        f"{endpoint.base_url}/embeddings",
        headers={"Authorization": f"Bearer {endpoint.key}"},
        json={"model": endpoint.model, "input": texts, "dimensions": DIMENSIONS},
        timeout=25,
    )
    result.raise_for_status()
    values = sorted(result.json()["data"], key=lambda item: item["index"])
    if [item["index"] for item in values] != list(range(len(texts))):
        raise ValueError("Embedding service returned incomplete results")
    return [item["embedding"] for item in values]


async def _gemini(client: httpx.AsyncClient, endpoint: Endpoint, texts: list[str], query: bool) -> list[list[float]]:
    # Gemini Embedding 2 takes the retrieval task as a text prefix, different for questions and documents.
    prefix = "task: question answering | query: " if query else "title: none | text: "
    name = f"models/{endpoint.model}"
    result = await client.post(
        f"https://generativelanguage.googleapis.com/v1beta/{name}:batchEmbedContents",
        headers={"x-goog-api-key": endpoint.key},
        json={"requests": [
            {"model": name, "content": {"parts": [{"text": prefix + text}]}, "outputDimensionality": DIMENSIONS}
            for text in texts
        ]},
        timeout=25,
    )
    result.raise_for_status()
    return [item["values"] for item in result.json()["embeddings"]]
