import asyncio
import base64
import io
import json
import wave
from dataclasses import replace
from urllib.parse import urlencode

import httpx
from websockets.asyncio.client import connect

from openmeet_api.core.ai import Endpoint


GEMINI_BACKUP = "gemini-3.8-flash-tts"
MAX_SAMPLES = 24000 * 2 * 45  # 45 seconds of 24 kHz, 16-bit mono audio


async def synthesize(client: httpx.AsyncClient, endpoint: Endpoint, text: str) -> bytes:
    if endpoint.provider == "gemini":
        try:
            return await _gemini(client, endpoint, text)
        except httpx.HTTPStatusError as error:
            # The free tier allows few voice requests a day, counted per model, so the sister model may have some left.
            if error.response.status_code != 429 or endpoint.model == GEMINI_BACKUP:
                raise
            return await _gemini(client, replace(endpoint, model=GEMINI_BACKUP), text)
    return await _openai(endpoint.key, endpoint.model, text)


async def _gemini(client: httpx.AsyncClient, endpoint: Endpoint, text: str) -> bytes:
    response = await client.post(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        headers={"x-goog-api-key": endpoint.key},
        json={
            "model": endpoint.model,
            "store": False,  # Google keeps interactions by default; meeting answers should not be kept.
            "input": [{"type": "user_input", "content": [{"type": "text", "text": text}]}],
            "response_format": {"type": "audio", "mime_type": "audio/l16", "sample_rate": 24000},
            "generation_config": {"speech_config": [{"voice": "Kore"}]},
        },
        timeout=20,
    )
    response.raise_for_status()
    samples = b"".join(
        base64.b64decode(part["data"], validate=True)
        for step in response.json().get("steps", []) if step.get("type") == "model_output"
        for part in step.get("content", []) if part.get("type") == "audio"
    )
    if not samples or len(samples) % 2:
        raise ValueError("The speech model returned incomplete audio")
    if len(samples) > MAX_SAMPLES:
        raise ValueError("Generated speech was too long")
    return to_wav(samples)


async def _openai(api_key: str, model: str, text: str) -> bytes:
    query = urlencode({"model": model})
    samples = bytearray()
    async with asyncio.timeout(20):
        async with connect(
            f"wss://api.openai.com/v1/realtime?{query}",
            additional_headers={"Authorization": f"Bearer {api_key}"},
            open_timeout=5, max_size=2**20,
        ) as socket:
            await socket.send(json.dumps({
                "type": "response.create",
                "response": {
                    "conversation": "none",
                    "instructions": "Read the supplied text verbatim in a clear speaking voice. Add no other words.",
                    "output_modalities": ["audio"],
                    "audio": {"output": {"format": {"type": "audio/pcm", "rate": 24000}, "voice": "marin"}},
                    "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}],
                },
            }))
            async for message in socket:
                event = json.loads(message)
                if event["type"] == "response.output_audio.delta":
                    samples.extend(base64.b64decode(event["delta"], validate=True))
                    if len(samples) > MAX_SAMPLES:
                        raise ValueError("Generated speech was too long")
                if event["type"] == "error":
                    raise ValueError("The speech model rejected the request")
                if event["type"] == "response.done":
                    if event["response"]["status"] != "completed" or not samples or len(samples) % 2:
                        raise ValueError("The speech model returned incomplete audio")
                    return to_wav(samples)
    raise ValueError("The speech connection closed before completion")


def to_wav(samples: bytes | bytearray) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(samples)
    return output.getvalue()
