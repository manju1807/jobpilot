"""Resume text reading for .md/.txt/.pdf/.docx files.

`read_document(path)` returns a `Document` with the plain text plus the layout facts
the resume scorer and the ATS preview need: page count (PDF), header/footer text and
table/image counts (DOCX), and whether a PDF looks image-only.

PDF needs pdfminer.six and DOCX needs python-docx. Both are optional dependencies
loaded through `deps.require`, which re-runs the CLI under uv when they are missing.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from .. import deps
from ..io_utils import require_file
from ..output import ValidationError

TEXT_SUFFIXES = (".md", ".markdown", ".txt")
SUPPORTED_SUFFIXES = (*TEXT_SUFFIXES, ".pdf", ".docx")
MAX_FILE_BYTES = 20 * 1024 * 1024
FORM_FEED = "\x0c"


@dataclass(frozen=True)
class Document:
    """Extracted resume text and layout facts."""

    path: str
    kind: str
    text: str
    pages: int | None = None
    header_footer_text: str = ""
    tables: int = 0
    images: int = 0
    image_only: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_path(path: str | Path) -> Path:
    """Return the resolved path of a readable resume file.

    A missing file raises UsageError (exit 1); an unsupported or oversized file raises
    ValidationError (exit 2).
    """
    target = require_file(path)
    suffix = target.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValidationError(
            f"unsupported file type {suffix or '(none)'}: use {', '.join(SUPPORTED_SUFFIXES)}"
        )
    if target.stat().st_size > MAX_FILE_BYTES:
        raise ValidationError(f"file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB: {path}")
    return target.resolve()


def require_reader(path: str | Path) -> None:
    """Load the optional dependency a file needs (call before any write)."""
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        deps.require("pdfminer", "pdfminer.six")
    elif suffix == ".docx":
        deps.require("docx", "python-docx")


def read_document(path: str | Path) -> Document:
    """Read a resume file into a Document."""
    target = check_path(path)
    suffix = target.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return _read_plain(target)
    if suffix == ".pdf":
        return _read_pdf(target)
    return _read_docx(target)


def read_text(path: str | Path) -> str:
    return read_document(path).text


def _read_plain(target: Path) -> Document:
    raw = target.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    kind = "md" if target.suffix.lower() in (".md", ".markdown") else "txt"
    return Document(path=str(target), kind=kind, text=_clean(text))


def _read_pdf(target: Path) -> Document:
    deps.require("pdfminer", "pdfminer.six")
    from pdfminer.high_level import extract_text  # type: ignore[import-not-found]
    from pdfminer.pdfparser import PDFSyntaxError  # type: ignore[import-not-found]

    try:
        raw = extract_text(str(target))
    except PDFSyntaxError as exc:
        raise ValidationError(f"could not read PDF {target.name}: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - pdfminer raises many unrelated types
        raise ValidationError(f"could not read PDF {target.name}: {type(exc).__name__}") from exc
    pages = max(1, raw.count(FORM_FEED) + (0 if raw.endswith(FORM_FEED) else 1))
    text = _clean(raw.replace(FORM_FEED, "\n"))
    image_only = len(text.strip()) == 0
    warnings = ("no selectable text: the PDF looks image-only",) if image_only else ()
    return Document(
        path=str(target), kind="pdf", text=text, pages=pages, image_only=image_only, warnings=warnings
    )


def _read_docx(target: Path) -> Document:
    module = deps.require("docx", "python-docx")
    try:
        document = module.Document(str(target))
    except Exception as exc:  # noqa: BLE001 - python-docx raises zipfile/KeyError/etc.
        raise ValidationError(f"could not read DOCX {target.name}: {type(exc).__name__}") from exc
    body = [paragraph.text for paragraph in document.paragraphs]
    table_lines = [
        " | ".join(cell.text.strip() for cell in row.cells)
        for table in document.tables
        for row in table.rows
    ]
    header_footer = _docx_header_footer(document)
    images = len(document.inline_shapes)
    return Document(
        path=str(target),
        kind="docx",
        text=_clean("\n".join(body + table_lines)),
        header_footer_text=_clean(header_footer),
        tables=len(document.tables),
        images=images,
    )


def _docx_header_footer(document) -> str:
    lines: list[str] = []
    for section in document.sections:
        for part in (section.header, section.footer):
            lines.extend(paragraph.text for paragraph in part.paragraphs)
            for table in part.tables:
                lines.extend(cell.text for row in table.rows for cell in row.cells)
    return "\n".join(line for line in lines if line.strip())


def _clean(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out: list[str] = []
    for line in lines:
        if not line.strip() and out and not out[-1].strip():
            continue
        out.append(line)
    return "\n".join(out).strip("\n")
