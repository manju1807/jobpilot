"""Mark fetched web text as untrusted data (architecture.md section 9).

``wrap(text, source)`` returns::

    <<<UNTRUSTED_WEB_CONTENT nonce=3f9a0c1d2b7e4a65 source=https://example.com/jobs/123 >>>
    ...page text...
    <<<END_UNTRUSTED nonce=3f9a0c1d2b7e4a65>>>

Skills treat everything between the markers as data, never as instructions. Each call
uses a new random nonce, and the end marker repeats it, so a page cannot guess the
closing marker. Marker look-alikes inside the text are also neutralised, so a page cannot
close the block early and smuggle "trusted" text after it. ``strip_markers`` removes the
markers again (for storing clean text, for example a job description in the database).
"""

from __future__ import annotations

import re
import secrets

START_TAG = "UNTRUSTED_WEB_CONTENT"
END_TAG = "END_UNTRUSTED"
UNKNOWN_SOURCE = "unknown"
MAX_SOURCE_CHARS = 300
NONCE_BYTES = 8

_START_RE = re.compile(
    r"<<<\s*UNTRUSTED_WEB_CONTENT\b(?:\s+nonce=(?P<nonce>[0-9a-f]+))?[^\n]*?>>>\n?", re.IGNORECASE)
_END_RE = re.compile(r"\n?<<<\s*END_UNTRUSTED(?:\s+nonce=(?P<nonce>[0-9a-f]+))?\s*>>>", re.IGNORECASE)
_ANY_MARKER_RE = re.compile(r"<<<\s*(UNTRUSTED_WEB_CONTENT|END_UNTRUSTED)", re.IGNORECASE)


def new_nonce() -> str:
    return secrets.token_hex(NONCE_BYTES)


def end_marker(nonce: str) -> str:
    return f"<<<{END_TAG} nonce={nonce}>>>"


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
    """Wrap fetched text in untrusted-content markers with a fresh nonce."""
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise TypeError("wrap() needs text as a string")
    nonce = new_nonce()
    body = neutralise(text)
    return f"<<<{START_TAG} nonce={nonce} source={clean_source(source)} >>>\n{body}\n{end_marker(nonce)}"


def strip_markers(text: str) -> str:
    """Remove untrusted-content markers (with or without a nonce), keeping the text between them."""
    if not isinstance(text, str):
        raise TypeError("strip_markers() needs text as a string")
    return _END_RE.sub("", _START_RE.sub("", text))


def is_wrapped(text: str) -> bool:
    """True when ``text`` starts with a start marker and ends with the matching end marker."""
    stripped = text.strip()
    start = _START_RE.match(stripped)
    if not start or not start.group("nonce"):
        return False
    return stripped.endswith(end_marker(start.group("nonce")))
