"""profile/text.py: reading .md/.txt/.pdf/.docx resumes."""

from __future__ import annotations

from pathlib import Path

import pytest

from jobpilot.output import UsageError, ValidationError
from jobpilot.profile import text as doc_text
from pdf_builder import build_blank_pdf, build_pdf

FIXTURES = Path(__file__).parent / "fixtures"
BASIC = FIXTURES / "resume_basic.md"


def test_reads_markdown_as_text():
    document = doc_text.read_document(BASIC)
    assert document.kind == "md"
    assert "Meera Kulkarni" in document.text
    assert document.pages is None and not document.image_only


def test_reads_txt_with_bom_and_crlf(tmp_path):
    target = tmp_path / "resume.txt"
    target.write_bytes("﻿Line one\r\n\r\n\r\nLine two\r\n".encode("utf-8"))
    document = doc_text.read_document(target)
    assert document.kind == "txt"
    assert document.text == "Line one\n\nLine two"


def test_rejects_missing_and_unsupported_files(tmp_path):
    with pytest.raises(UsageError, match="file not found"):  # missing file: usage, exit 1
        doc_text.read_document(tmp_path / "nope.md")
    odd = tmp_path / "resume.rtf"
    odd.write_text("x", encoding="utf-8")
    with pytest.raises(ValidationError, match="unsupported file type"):
        doc_text.read_document(odd)


def test_sha256_is_stable():
    assert doc_text.sha256_file(BASIC) == doc_text.sha256_file(BASIC)
    assert len(doc_text.sha256_file(BASIC)) == 64


def test_reads_generated_pdf(tmp_path):
    pytest.importorskip("pdfminer")
    lines = BASIC.read_text(encoding="utf-8").splitlines()
    pdf = build_pdf(tmp_path / "resume.pdf", lines)
    document = doc_text.read_document(pdf)
    assert document.kind == "pdf"
    assert document.pages == 1
    assert "meera.kulkarni@example.com" in document.text
    assert not document.image_only


def test_blank_pdf_is_image_only(tmp_path):
    pytest.importorskip("pdfminer")
    document = doc_text.read_document(build_blank_pdf(tmp_path / "scan.pdf"))
    assert document.image_only
    assert document.warnings


def test_corrupt_pdf_raises_validation_error(tmp_path):
    pytest.importorskip("pdfminer")
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf at all")
    with pytest.raises(ValidationError):
        doc_text.read_document(bad)


def test_reads_docx_with_header_and_table(tmp_path):
    docx = pytest.importorskip("docx")
    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = "header.person@example.com | +91 90000 44444"
    document.add_paragraph("Experience")
    document.add_paragraph("- Built things")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Python"
    table.rows[0].cells[1].text = "SQL"
    target = tmp_path / "resume.docx"
    document.save(target)
    result = doc_text.read_document(target)
    assert result.kind == "docx"
    assert "header.person@example.com" in result.header_footer_text
    assert "header.person@example.com" not in result.text
    assert result.tables == 1
    assert "Python | SQL" in result.text
