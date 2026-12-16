"""Resume upload validation and text extraction (PDF / DOCX)."""
import io
import uuid
import zipfile

import pdfplumber
from docx import Document

from .. import config
from ..util import ApiError


def save_resume(file_storage, user_id: int) -> tuple[str, str, str]:
    """Return (stored_name, original_name, extracted_text)."""
    original = (file_storage.filename or "").replace("\\", "/").split("/")[-1][:120]
    ext = original.lower().rsplit(".", 1)[-1] if "." in original else ""
    if ext not in ("pdf", "docx"):
        raise ApiError("Upload a PDF or DOCX file.")
    data = file_storage.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise ApiError(f"The file is larger than {config.MAX_UPLOAD_MB} MB.")
    try:
        if ext == "pdf":
            if not data.startswith(b"%PDF"):
                raise ValueError("not a PDF")
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                text = "\n".join(page.extract_text() or "" for page in pdf.pages[:10])
        else:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if sum(i.file_size for i in zf.infolist()) > 50 * 1024 * 1024:
                    raise ValueError("archive too large")
            doc = Document(io.BytesIO(data))
            parts = [p.text for p in doc.paragraphs]
            parts += [c.text for t in doc.tables for r in t.rows for c in r.cells]
            text = "\n".join(parts)
    except ApiError:
        raise
    except Exception:
        raise ApiError("That file could not be read. Upload a valid PDF or DOCX.")
    stored = f"{user_id}_{uuid.uuid4().hex}.{ext}"  # never trust the client filename on disk
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (config.UPLOAD_DIR / stored).write_bytes(data)
    return stored, original, text[:20000]
