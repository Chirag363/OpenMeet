import asyncio
import json
import sys
from contextlib import suppress
from pathlib import Path

from .content import MAX_UPLOAD, DocumentError


PDF_SECONDS = 20
PDF_MEMORY = 512 * 1024 * 1024
LIMIT_MESSAGE = "This PDF exceeded the extraction limits. Split it into smaller files or upload text."


async def extract_pdf_chunks(contents: bytes) -> list[tuple[int | None, str]]:
    if len(contents) > MAX_UPLOAD:
        raise DocumentError("Upload a PDF of at most 5 MB.")
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-E", "-s", "-B", "-m", "openmeet_api.features.knowledge.pdf",
        cwd=Path(__file__).resolve().parents[3], env={},
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    communication = asyncio.create_task(process.communicate(contents))
    try:
        output, _ = await asyncio.wait_for(asyncio.shield(communication), timeout=PDF_SECONDS)
    except TimeoutError:
        raise DocumentError(LIMIT_MESSAGE) from None
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
        if not communication.done():
            # Keep draining the pipes until the killed process exits.
            await communication
        await process.wait()

    if process.returncode < 0:
        raise DocumentError(LIMIT_MESSAGE)
    if process.returncode != 0:
        raise DocumentError("OpenMeet could not start the PDF extractor. Check the worker setup.")
    result = json.loads(output)
    if "error" in result:
        raise DocumentError(result["error"])
    return [(page, text) for page, text in result["chunks"]]


def main() -> None:
    import resource

    for limit, budget in ((resource.RLIMIT_AS, PDF_MEMORY), (resource.RLIMIT_CPU, PDF_SECONDS)):
        _, hard = resource.getrlimit(limit)
        effective = budget if hard == resource.RLIM_INFINITY else min(budget, hard)
        resource.setrlimit(limit, (effective, effective))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    try:
        from .content import extract_chunks

        contents = sys.stdin.buffer.read(MAX_UPLOAD + 1)
        if len(contents) > MAX_UPLOAD:
            raise DocumentError("Upload a PDF of at most 5 MB.")
        result = {"chunks": extract_chunks("upload.pdf", contents)}
        output = json.dumps(result).encode("utf-8")
    except DocumentError as error:
        output = json.dumps({"error": str(error)}).encode("utf-8")
    except MemoryError:
        output = json.dumps({"error": LIMIT_MESSAGE}).encode("utf-8")
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
