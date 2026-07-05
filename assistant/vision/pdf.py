"""PDF text extraction via PyMuPDF (fitz)."""

from __future__ import annotations

from pathlib import Path

from assistant.automation.common import run_blocking, truncate

_MAX_PAGES = 50


def _read_sync(path: str, max_chars: int) -> str:
    import fitz  # PyMuPDF

    file = Path(path).expanduser()
    if not file.is_file():
        return f"No such file: {file}"
    try:
        doc = fitz.open(file)
    except Exception as exc:
        return f"Could not open PDF: {exc}"
    try:
        chunks: list[str] = []
        pages_read = min(doc.page_count, _MAX_PAGES)
        empty = 0
        for index in range(pages_read):
            text = doc.load_page(index).get_text().strip()
            if text:
                chunks.append(f"--- page {index + 1} ---\n{text}")
            else:
                empty += 1
        if not chunks:
            return (
                f"{file.name} has {doc.page_count} page(s) but no extractable text "
                "(it may be scanned images)."
            )
        header = f"{file.name} — {doc.page_count} page(s)"
        if empty:
            header += f" ({empty} had no text)"
        return truncate(header + "\n\n" + "\n\n".join(chunks), max_chars)
    finally:
        doc.close()


async def read_pdf(path: str, max_chars: int = 8000) -> str:
    return await run_blocking(_read_sync, path, max_chars)
