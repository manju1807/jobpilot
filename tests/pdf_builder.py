"""Build tiny text-only PDFs for tests (stdlib only, no reportlab).

`build_pdf(lines)` writes one page per chunk of lines in Helvetica 10 pt.
`build_blank_pdf()` writes a page with no text, which reads as an image-only PDF.
"""

from __future__ import annotations

from pathlib import Path

LINES_PER_PAGE = 60
LINE_HEIGHT = 12
TOP_Y = 780
LEFT_X = 50


def _escape(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _page_stream(lines: list[str]) -> bytes:
    parts = ["BT", "/F1 10 Tf", f"{LINE_HEIGHT} TL", f"{LEFT_X} {TOP_Y} Td"]
    for line in lines:
        parts.append(f"({_escape(line)}) Tj T*")
    parts.append("ET")
    return "\n".join(parts).encode("latin-1")


def _assemble(streams: list[bytes]) -> bytes:
    count = len(streams)
    page_ids = [4 + 2 * index for index in range(count)]
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: ("<< /Type /Pages /Kids [" + " ".join(f"{pid} 0 R" for pid in page_ids)
            + f"] /Count {count} >>").encode(),
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    for pid, stream in zip(page_ids, streams):
        objects[pid] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                        f"/Resources << /Font << /F1 3 0 R >> >> /Contents {pid + 1} 0 R >>").encode()
        objects[pid + 1] = f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode() + objects[number] + b"\nendobj\n"
    xref = len(out)
    total = max(objects) + 1
    out += f"xref\n0 {total}\n0000000000 65535 f \n".encode()
    for number in range(1, total):
        out += f"{offsets.get(number, 0):010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {total} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def build_pdf(path: Path, lines: list[str]) -> Path:
    chunks = [lines[i:i + LINES_PER_PAGE] for i in range(0, len(lines), LINES_PER_PAGE)] or [[]]
    path.write_bytes(_assemble([_page_stream(chunk) for chunk in chunks]))
    return path


def build_blank_pdf(path: Path) -> Path:
    path.write_bytes(_assemble([b"q Q"]))
    return path
