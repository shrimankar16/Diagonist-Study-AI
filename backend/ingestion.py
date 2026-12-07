"""
ingestion.py - Turn an uploaded PDF/TXT into searchable, citable chunks.

Pipeline
--------
1. extract_pages()   -> list of (page_number, text). PDFs use PyMuPDF; text
                        files are cut into virtual "pages" of ~3000 characters
                        so that citations still have a page number.
2. build_chunks()    -> splits every page into ~600-character overlapping
                        chunks and tags each with filename, doc_type, page and
                        the nearest section heading above it.
3. ingest_document() -> saves the file, chunks it, embeds the chunks and stores
                        them in the user's vector collection + a DB row.
"""
import re
import uuid
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
from fastapi import HTTPException
from sqlalchemy.orm import Session

from .config import DOC_TYPES, settings
from .database import Document, User

ALLOWED_EXTENSIONS = {".pdf", ".txt"}
TXT_PAGE_CHARS = 3000  # size of a virtual page for .txt files

# Words that may stay lower-case inside a Title Case heading.
_SMALL_WORDS = {"of", "and", "the", "in", "on", "to", "for", "a", "an", "vs", "with", "or"}
_NUMBERED_HEADING = re.compile(r"^(\d+(\.\d+)*[.)]?|chapter\s+\d+|unit\s+\d+|section\s+\d+|module\s+\d+)[\s:.-]+\S", re.I)


# ------------------------------------------------------------------ extraction
def extract_pages(file_path: str | Path) -> list[tuple[int, str]]:
    """Return [(page_number, page_text), ...] for a .pdf or .txt file.
    Page numbers start at 1. Empty pages are skipped."""
    path = Path(file_path)
    pages: list[tuple[int, str]] = []

    if path.suffix.lower() == ".pdf":
        try:
            doc = fitz.open(path)
        except Exception as exc:
            raise HTTPException(400, f"Could not read this PDF: {exc}") from exc
        with doc:
            for i, page in enumerate(doc):
                text = page.get_text("text").strip()
                if text:
                    pages.append((i + 1, text))
    else:
        text = path.read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n").strip()
        # A form-feed character (\f) is the classic page break; honour it if present.
        if "\f" in text:
            parts = [p.strip() for p in text.split("\f")]
            pages = [(i + 1, p) for i, p in enumerate(parts) if p]
        else:
            pages = _virtual_pages(text)
    return pages


def _virtual_pages(text: str) -> list[tuple[int, str]]:
    """Cut long plain text into ~3000-character pages on line boundaries."""
    pages, buf, num = [], [], 1
    size = 0
    for line in text.split("\n"):
        buf.append(line)
        size += len(line) + 1
        if size >= TXT_PAGE_CHARS:
            pages.append((num, "\n".join(buf).strip()))
            buf, size, num = [], 0, num + 1
    if "".join(buf).strip():
        pages.append((num, "\n".join(buf).strip()))
    return [p for p in pages if p[1]]


# ------------------------------------------------------------------ chunking
def is_heading(line: str) -> bool:
    """Heuristic: is this single line a section heading?
    Headings are short, do not end like a sentence and are either numbered
    ("2.1 Entropy"), ALL CAPS, or Title Case."""
    s = line.strip()
    if len(s) < 3 or len(s) > 80 or s.endswith((".", ",", ";", "?", ":")):
        return False
    if _NUMBERED_HEADING.match(s):
        return True
    words = s.split()
    if len(words) > 8 or not any(c.isalpha() for c in s):
        return False
    if s.isupper():
        return True
    return all(w[0].isupper() or not w[0].isalpha() or w.lower() in _SMALL_WORDS for w in words)


def split_text(text: str, size: int | None = None, overlap: int | None = None) -> list[str]:
    """Split text into overlapping windows of about `size` characters.
    Unlike a blind slice, cuts are moved to the nearest space so words are never
    broken in half. Each window repeats the last `overlap` characters of the
    previous one, so a sentence at the boundary is still fully visible once."""
    size = size or settings.chunk_size
    overlap = overlap if overlap is not None else settings.chunk_overlap
    text = re.sub(r"\s+", " ", text).strip()
    pieces: list[str] = []
    start, n = 0, len(text)
    while start < n:
        end = min(start + size, n)
        if end < n:
            cut = text.rfind(" ", start + size // 2, end)
            if cut != -1:
                end = cut
        piece = text[start:end].strip()
        if len(piece) >= 30 or (piece and not pieces):
            pieces.append(piece)
        if end >= n:
            break
        start = max(end - overlap, start + 1)       # step back by `overlap`
        nxt = text.find(" ", start, end)            # ...then snap to a word start
        if nxt != -1:
            start = nxt + 1
    return pieces


def build_chunks(pages: list[tuple[int, str]], filename: str, doc_type: str) -> list[dict]:
    """Create chunk dicts: {"text": ..., "metadata": {...}} for every page.

    Chunks never cross a page boundary (so the page number in a citation is
    always exact) and never cross a heading (so section_heading is accurate).
    """
    chunks: list[dict] = []
    heading = ""  # heading carries over to following pages until a new one appears

    for page_no, page_text in pages:
        buffer: list[str] = []
        has_body = False  # True once the buffer holds text other than headings

        def flush():
            """Chunk whatever text is buffered under the current heading."""
            if not buffer:
                return
            for piece in split_text(" ".join(buffer)):
                chunks.append(
                    {
                        "text": piece,
                        "metadata": {
                            "filename": filename,
                            "doc_type": doc_type,
                            "page": page_no,
                            "section_heading": heading,
                        },
                    }
                )
            buffer.clear()

        for line in page_text.split("\n"):
            if is_heading(line):
                # Start a new chunk group only if the previous section had real
                # text. Consecutive headings (e.g. a syllabus) stay together.
                if has_body:
                    flush()
                    has_body = False
                heading = line.strip()
                buffer.append(heading)  # keep the heading in the text: it helps retrieval
            elif line.strip():
                buffer.append(line.strip())
                has_body = True
        flush()

    # Give every chunk a stable index (used for ids and ordering).
    for i, c in enumerate(chunks):
        c["metadata"]["chunk_index"] = i
    return chunks


# ------------------------------------------------------------------ full flow
def validate_upload(filename: str, doc_type: str, size_bytes: int, head: bytes) -> str:
    """Reject bad uploads early. Returns the lower-cased extension."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Only .pdf and .txt files are supported.")
    if doc_type not in DOC_TYPES:
        raise HTTPException(400, f"doc_type must be one of {sorted(DOC_TYPES)}.")
    if size_bytes == 0:
        raise HTTPException(400, "The file is empty.")
    if size_bytes > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB.")
    if ext == ".pdf" and not head.startswith(b"%PDF"):
        raise HTTPException(400, "This file is not a valid PDF.")
    return ext


def ingest_document(db: Session, user: User, filename: str, doc_type: str, content: bytes) -> Document:
    """Save, chunk, embed and index one uploaded file. Returns the Document row."""
    # Imported here to avoid a circular import (rag_engine does not import ingestion).
    from . import rag_engine

    ext = validate_upload(filename, doc_type, len(content), content[:8])
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(filename).name)

    # Store the raw file under a unique name so two uploads never overwrite each other.
    user_dir = settings.upload_dir / str(user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    stored = user_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
    stored.write_bytes(content)

    pages = extract_pages(stored)
    chunks = build_chunks(pages, safe_name, doc_type)
    if not chunks:
        stored.unlink(missing_ok=True)
        raise HTTPException(
            400, "No readable text found. Scanned/image-only PDFs are not supported (no OCR)."
        )

    doc = Document(
        user_id=user.id, filename=safe_name, doc_type=doc_type, stored_path=str(stored),
        page_count=len(pages), chunk_count=len(chunks),
    )
    db.add(doc)
    db.flush()  # assigns doc.id without committing yet

    try:
        rag_engine.index_chunks(user.id, doc.id, chunks)
    except Exception:
        db.rollback()
        stored.unlink(missing_ok=True)
        raise
    db.commit()
    return doc


def load_document_text(doc: Document) -> str:
    """Clean full text of a stored document (pages joined by blank lines).
    Used for syllabus / past-paper analysis, where we need the original line
    structure and NOT the overlapping chunks."""
    return "\n\n".join(text for _, text in extract_pages(doc.stored_path))
