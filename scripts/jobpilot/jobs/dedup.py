"""Duplicate detection for jobs.

* `dedup_key(company, title, location)`: exact key from normalised company, title and
  first location token. `job add` and `job feed` reuse a job whose key already exists.
* `find_duplicates(rows)`: near-duplicates for `job dedup`: same normalised company,
  similar title (after synonym folding such as developer -> engineer) and the same
  or an unknown location. The oldest job in each group is kept.
"""

from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher

LEGAL_SUFFIXES = (
    "private limited", "pvt ltd", "pvt. ltd.", "pvt", "limited", "ltd", "llc", "llp", "inc",
    "incorporated", "corp", "corporation", "co", "gmbh", "plc", "pte ltd", "pte", "bv", "sa", "ag",
)
TITLE_WORDS = {
    "sr": "senior", "snr": "senior", "jr": "junior", "jnr": "junior", "mgr": "manager",
    "engg": "engineer", "eng": "engineer", "dev": "developer", "swe": "software engineer",
    "sde": "software engineer", "fe": "frontend", "be": "backend",
}
SIMILAR_WORDS = {"developer": "engineer", "programmer": "engineer"}
SENIORITY = {"intern", "trainee", "junior", "senior", "lead", "staff", "principal", "head", "director"}
TOKEN_THRESHOLD = 0.75
RATIO_THRESHOLD = 0.88


def normalise_company(company: str | None) -> str:
    text = re.sub(r"[^\w&\s]", " ", (company or "").lower())
    text = re.sub(r"\s+", " ", text).strip()
    changed = True
    while changed and text:
        changed = False
        for suffix in LEGAL_SUFFIXES:
            plain = re.sub(r"[^\w\s]", "", suffix)
            if text.endswith(" " + plain):
                text = text[: -len(plain) - 1].strip()
                changed = True
    return text


def normalise_title(title: str | None) -> str:
    text = (title or "").lower().replace("&", " and ")
    text = re.sub(r"\b(front|back)[\s\-]?end\b", r"\1end", text)
    text = re.sub(r"\bfull[\s\-]?stack\b", "fullstack", text)
    text = re.sub(r"[^\w+#\s]", " ", text)
    words = [TITLE_WORDS.get(word, word) for word in text.split()]
    return " ".join(" ".join(words).split())


def normalise_location(location: str | None) -> str:
    first = re.split(r"[,/;|(]|\s-\s", (location or "").lower(), maxsplit=1)[0]
    return re.sub(r"[^\w\s]", "", first).strip()


def dedup_key(company: str | None, title: str | None, location: str | None) -> str:
    return "|".join((normalise_company(company), normalise_title(title), normalise_location(location)))


def jd_hash(text: str | None) -> str | None:
    """sha256 of the JD text with case and whitespace normalised (None for empty text)."""
    normal = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha256(normal.encode("utf-8")).hexdigest() if normal else None


def _similar_tokens(title: str) -> list[str]:
    return [SIMILAR_WORDS.get(word, word) for word in normalise_title(title).split()]


def titles_similar(one: str | None, two: str | None) -> bool:
    """True when two titles name the same role (same seniority, near-identical words)."""
    left, right = _similar_tokens(one or ""), _similar_tokens(two or "")
    if not left or not right:
        return False
    if (set(left) & SENIORITY) != (set(right) & SENIORITY):
        return False
    union = set(left) | set(right)
    overlap = len(set(left) & set(right)) / len(union)
    ratio = SequenceMatcher(None, " ".join(left), " ".join(right)).ratio()
    return overlap >= TOKEN_THRESHOLD or ratio >= RATIO_THRESHOLD


def same_place(one: str | None, two: str | None) -> bool:
    left, right = normalise_location(one), normalise_location(two)
    return not left or not right or left == right


def is_duplicate(keep: dict, other: dict) -> bool:
    company = normalise_company(keep.get("company"))
    if not company or company != normalise_company(other.get("company")):
        return False
    return titles_similar(keep.get("title"), other.get("title")) and same_place(
        keep.get("location"), other.get("location")
    )


def _age(row: dict) -> tuple:
    return (row.get("first_seen") or "", row.get("id") or 0)


def find_duplicates(rows: list[dict]) -> list[dict]:
    """Groups of near-duplicates: [{keep: row, duplicates: [row, ...]}], oldest kept."""
    ordered = sorted(rows, key=_age)
    used: set[int] = set()
    groups = []
    for index, keep in enumerate(ordered):
        if keep["id"] in used:
            continue
        dups = [row for row in ordered[index + 1:] if row["id"] not in used and is_duplicate(keep, row)]
        if dups:
            used.update(row["id"] for row in dups)
            groups.append({"keep": keep, "duplicates": dups})
    return groups
