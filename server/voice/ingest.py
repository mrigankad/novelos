"""Turn uploaded files into plain sample text."""

from __future__ import annotations

import io
import zipfile

from core.prose_sanitize import extract_html_comments, strip_state_blocks

ALLOWED = (".txt", ".md", ".docx")
MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # the file as uploaded
MAX_UNPACKED_BYTES = 200 * 1024 * 1024  # a .docx unpacked; guards against zip bombs


def _check_docx_budget(data: bytes) -> None:
    """Refuse a .docx whose parts would unpack to more than MAX_UNPACKED_BYTES. The sizes
    are the ones the archive declares; the reader below also stops at the cap."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            total = sum(info.file_size for info in z.infolist())
    except zipfile.BadZipFile as e:
        raise ValueError("That .docx file is not a valid Word document.") from e
    if total > MAX_UNPACKED_BYTES:
        raise ValueError("That .docx file is too large once unpacked.")


def docx_available() -> bool:
    try:
        import docx  # noqa: F401
    except ImportError:
        return False
    return True


def read_upload(filename: str, data: bytes) -> str:
    name = (filename or "").lower()
    if not name.endswith(ALLOWED):
        raise ValueError("Upload a .txt, .md or .docx file.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Uploads are limited to 15 MB.")
    if name.endswith(".docx"):
        if not docx_available():
            raise ValueError("Install python-docx to read .docx files.")
        _check_docx_budget(data)
        import docx
        doc = docx.Document(io.BytesIO(data))
        text = "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
    else:
        text = data.decode("utf-8-sig", errors="replace")
    return clean(text)


def clean(text: str) -> str:
    """Strip HTML comments / state blocks; keep the author's punctuation intact."""
    body, _meta = extract_html_comments(text or "")
    return strip_state_blocks(body).strip()
