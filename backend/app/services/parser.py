"""Extract text from uploaded resumes / JDs (PDF, DOCX, TXT)."""
import io

from docx import Document
from pypdf import PdfReader

ALLOWED = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "text/plain": "txt",
}
MAX_BYTES = 10 * 1024 * 1024


def kind_for(filename: str, content_type: str | None) -> str | None:
    if content_type in ALLOWED:
        return ALLOWED[content_type]
    ext = (filename or "").rsplit(".", 1)[-1].lower()
    return ext if ext in ("pdf", "docx", "txt") else None


def extract_text(data: bytes, kind: str) -> str:
    if kind == "pdf":
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if kind == "docx":
        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts)
    return data.decode("utf-8", errors="replace")
