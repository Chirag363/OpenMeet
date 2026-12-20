import asyncio
import base64
import io
import json
import wave
from urllib.parse import urlencode

from websockets.asyncio.client import connect


async def synthesize(api_key: str, model: str, text: str) -> bytes:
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
                    if len(samples) > 24000 * 2 * 45:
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
