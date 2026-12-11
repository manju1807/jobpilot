"""Inline markup for resume text: ``**bold**`` marks a result or scale figure.

Everything else is plain text. Each output format escapes the text its own way, so
resume data can never inject LaTeX commands or Markdown structure.
"""

from __future__ import annotations

import re
import urllib.parse

_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_LATEX_SPECIALS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_LATEX_RE = re.compile("|".join(re.escape(ch) for ch in _LATEX_SPECIALS))
_SPACE_RE = re.compile(r"[\s\x00-\x1f\x7f]+")
LINK_SCHEMES = ("http", "https", "mailto", "tel")


def segments(text: str) -> list[tuple[str, bool]]:
    """Split text into (part, is_bold) pairs; an unpaired ``**`` stays literal."""
    parts: list[tuple[str, bool]] = []
    position = 0
    for match in _BOLD_RE.finditer(text):
        if match.start() > position:
            parts.append((text[position:match.start()], False))
        parts.append((match.group(1), True))
        position = match.end()
    if position < len(text):
        parts.append((text[position:], False))
    return parts


def one_line(text: str) -> str:
    return _SPACE_RE.sub(" ", text or "").strip()


def plain(text: str) -> str:
    """Text without the bold markers."""
    return "".join(part for part, _ in segments(one_line(text)))


def latex_escape(text: str) -> str:
    """Escape LaTeX specials; runs of whitespace become one space (edges kept)."""
    return _LATEX_RE.sub(lambda m: _LATEX_SPECIALS[m.group(0)], _SPACE_RE.sub(" ", text or ""))


def latex(text: str) -> str:
    """Escaped LaTeX with ``\\hl{...}`` for bold segments."""
    return "".join(rf"\hl{{{latex_escape(part)}}}" if bold else latex_escape(part)
                   for part, bold in segments(one_line(text)))


def markdown(text: str) -> str:
    """Markdown with bold kept; characters that start Markdown structure are escaped."""
    out = []
    for part, bold in segments(one_line(text)):
        safe = re.sub(r"([\\`*_\[\]<>])", r"\\\1", part)
        out.append(f"**{safe}**" if bold else safe)
    return "".join(out)


# Characters a URL may not hold here: TeX reads `^^5c` as a backslash, `$` and `&` change
# mode or break the line, and the rest end the argument or the link.
_URL_FORBIDDEN = set(" {}\\<>\"`^|$&")


def safe_url(url: str) -> str | None:
    """A URL usable in a LaTeX link, or None. Only http(s), mailto and tel; printable ASCII only."""
    url = (url or "").strip()
    if not url or any(not 0x20 < ord(ch) < 0x7f or ch in _URL_FORBIDDEN for ch in url):
        return None
    if urllib.parse.urlsplit(url).scheme.lower() not in LINK_SCHEMES:
        return None
    return url


def latex_url(url: str) -> str:
    """A URL already checked by `safe_url`, safe inside a macro argument.

    `~` and `_` are percent-encoded (RFC 3986 treats both forms as the same URL), then
    `%` and `#` are escaped for hyperref.
    """
    encoded = url.replace("~", "%7E").replace("_", "%5F")
    return encoded.replace("%", r"\%").replace("#", r"\#")


def shown_url(url: str) -> str:
    """The link text when none is given: the URL without scheme, www. and a trailing slash."""
    shown = re.sub(r"^(https?://)?(www\.)?", "", url.strip())
    return shown.rstrip("/")


def tel_url(phone: str) -> str | None:
    digits = re.sub(r"[^\d+]", "", phone or "")
    return f"tel:{digits}" if len(digits.lstrip("+")) >= 5 else None
