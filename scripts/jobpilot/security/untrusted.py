"""Mark fetched web text as untrusted data (architecture.md section 9).

``wrap(text, source)`` returns::

    <<<UNTRUSTED_WEB_CONTENT source=https://example.com/jobs/123 >>>
    ...page text...
    <<<END_UNTRUSTED>>>

Skills treat everything between the markers as data, never as instructions. Marker
look-alikes inside the text are neutralised first, so a page cannot close the block
early and smuggle "trusted" text after it. ``strip_markers`` removes the markers again
(for storing clean text, for example a job description in the database).
"""

from __future__ import annotations

import re

START_TAG = "UNTRUSTED_WEB_CONTENT"
END_MARKER = "<<<END_UNTRUSTED>>>"
UNKNOWN_SOURCE = "unknown"
MAX_SOURCE_CHARS = 300

_START_RE = re.compile(r"<<<\s*UNTRUSTED_WEB_CONTENT\b[^\n]*?>>>\n?", re.IGNORECASE)
_END_RE = re.compile(r"\n?<<<\s*END_UNTRUSTED\s*>>>", re.IGNORECASE)
_ANY_MARKER_RE = re.compile(r"<<<\s*(UNTRUSTED_WEB_CONTENT|END_UNTRUSTED)", re.IGNORECASE)


def clean_source(source: str | None) -> str:
    """Make ``source`` safe for the start marker: one line, no spaces, no ``>>>``."""
    text = "".join(ch for ch in str(source or "") if ch.isprintable())
    text = re.sub(r"\s+", "%20", text.strip()).replace(">", "%3E").replace("<", "%3C")
    if not text:
        return UNKNOWN_SOURCE
    return text[:MAX_SOURCE_CHARS]


def neutralise(text: str) -> str:
    """Defuse marker look-alikes so the text cannot open or close a block."""
    return _ANY_MARKER_RE.sub(lambda match: "<<[" + match.group(1) + "]", text)


def wrap(text: str, source: str | None) -> str:
    """Wrap fetched text in untrusted-content markers."""
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise TypeError("wrap() needs text as a string")
    body = neutralise(text)
    return f"<<<{START_TAG} source={clean_source(source)} >>>\n{body}\n{END_MARKER}"


def strip_markers(text: str) -> str:
    """Remove untrusted-content markers, keeping the text between them."""
    if not isinstance(text, str):
        raise TypeError("strip_markers() needs text as a string")
    return _END_RE.sub("", _START_RE.sub("", text))


def is_wrapped(text: str) -> bool:
    """True when ``text`` starts with a start marker and ends with the end marker."""
    stripped = text.strip()
    return bool(_START_RE.match(stripped)) and stripped.endswith(END_MARKER)
