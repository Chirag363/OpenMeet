import io
from pathlib import Path

MAX_UPLOAD = 5 * 1024 * 1024
MAX_TEXT = 300_000
PIECE, OVERLAP = 1150, 180
FORMATS = {".pdf", ".md", ".txt"}


class DocumentError(ValueError):
    pass


def extract_chunks(filename: str, contents: bytes) -> list[tuple[int | None, str]]:
    if Path(filename).suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(contents))
            if reader.is_encrypted or len(reader.pages) > 100:
                raise DocumentError("Upload an unlocked PDF with at most 100 pages.")
            pages = ((number, page.extract_text() or "") for number, page in enumerate(reader.pages, 1))
            return split_pages(pages)
        except (DocumentError, MemoryError):
            raise
        except Exception:
            raise DocumentError("OpenMeet could not read text from this PDF.") from None
    try:
        text = contents.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DocumentError("Save text and Markdown files as UTF-8.") from None
    return split_pages([(None, text)])


def split_text(text: str) -> list[str]:
    """Pieces of at most PIECE characters that end at a paragraph, line, or word, and overlap a little."""
    pieces, start = [], 0
    while len(text) - start > PIECE:
        window = text[start:start + PIECE]
        breaks = (window.rfind(mark) for mark in ("\n\n", "\n", " "))
        end = start + next((at for at in breaks if at > PIECE // 2), PIECE)
        pieces.append(text[start:end].strip())
        start = max(end - OVERLAP, text.find(" ", end - OVERLAP, end) + 1)  # Start on a whole word if there is one.
    return [piece for piece in [*pieces, text[start:].strip()] if piece]


def split_pages(pages) -> list[tuple[int | None, str]]:
    result = []
    size = 0
    for page, text in pages:
        text = text.replace("\0", "").strip()
        size += len(text)
        if size > MAX_TEXT:
            raise DocumentError("Split this document into files with at most 300,000 text characters.")
        result.extend((page, chunk) for chunk in split_text(text))
    if not result:
        raise DocumentError("Upload a document that contains selectable text.")
    if len(result) > 400:
        raise DocumentError("Split this document into smaller sections.")
    return result
