"""100-point resume score (architecture.md section 12; rubric in references/rubrics/resume-100.md).

| Category                    | Points | Checks                                   |
|-----------------------------|--------|------------------------------------------|
| ATS parseability            | 15     | A1-A5                                    |
| Structure and length        | 10     | B1-B4                                    |
| Contact and links           | 5      | C1-C3                                    |
| Impact bullets              | 25     | D1, D2, D4, D5 deterministic; D3 judged  |
| Skills                      | 10     | E1-E3                                    |
| JD match                    | 20     | F1 (only with a JD; else total /80)      |
| Projects, education, extras | 10     | G1-G3                                    |
| Language and polish         | 5      | H1, H2 judged                            |

Judged checks (D3, H1, H2) get a provisional deterministic estimate until the skill
passes model judgments with `--judgments`. A parse failure caps the total at 40.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ..output import ValidationError
from ..profile import extract, sections
from . import jdmatch

CATEGORIES = (
    ("ats", "ATS parseability", 15), ("structure", "Structure and length", 10),
    ("contact", "Contact and links", 5), ("impact", "Impact bullets", 25),
    ("skills", "Skills", 10), ("jd", "JD match", 20),
    ("extras", "Projects, education, extras", 10), ("language", "Language and polish", 5),
)
JUDGED = {"D3": 5.0, "H1": 3.0, "H2": 2.0}
JUDGMENT_ALIASES = {"impact_quality": "D3", "language_polish": "H1", "language_wording": "H2"}
GATE_CAP = 40.0
MIN_TEXT_CHARS = 300
FRESHER_MONTHS, MID_MONTHS = 24, 60
WORDS_PER_PAGE = 550
LENGTH_LIMITS = {"fresher": (400, 750, 1), "mid": (400, 750, 1), "senior": (450, 1100, 2)}
LENGTH_TOLERANCE = 0.2
QUANT_TARGET = {"fresher": 0.3, "mid": 0.5, "senior": 0.5}
VERB_TARGET, XYZ_TARGET, EVIDENCE_TARGET, CONCISE_TARGET = 0.8, 0.5, 0.6, 0.9
MAX_BULLET_WORDS, MIN_BULLET_WORDS = 32, 6
RECENT_ROLES, RECENT_MIN, RECENT_MAX = 2, 3, 5
SKILLS_MAX_LINES, SKILLS_MAX_ITEMS = 8, 40
GARBLED_LIMIT = 0.02
BANDS = ((90, "excellent"), (80, "strong"), (65, "needs targeted fixes"), (0, "needs major rework"))
TOP_FIXES = 5

ACTION_VERBS = frozenset("""
accelerated achieved added analysed analyzed architected audited automated balanced benchmarked
boosted built captured centralised centralized championed coded collaborated compiled composed
configured consolidated constructed containerised containerized converted coordinated created cut
debugged decreased defined delivered deployed designed detected developed diagnosed digitised
digitized directed discovered documented doubled drafted drove eliminated enabled engineered
enhanced established evaluated expanded experimented extended extracted facilitated fixed forecast
forecasted formulated founded generated grew guided halved identified implemented improved
increased initiated innovated instrumented integrated introduced invented investigated launched
led lowered maintained managed mapped mentored merged migrated minimised minimized modelled modeled
modernised modernized monitored negotiated onboarded optimised optimized orchestrated organised
organized overhauled owned packaged partnered patched performed piloted pioneered planned
predicted prepared presented prevented prioritised prioritized produced profiled programmed
prototyped published raised ran rebuilt reduced refactored released remodelled removed rendered
reorganised replaced reported researched resolved restructured revamped reviewed rewrote saved
scaled scoped scripted secured segmented served shipped simplified slashed solved sped
spearheaded standardised standardized started streamlined strengthened structured tested
trained transformed translated tripled troubleshot tuned unified upgraded validated visualised
visualized won wrote
""".split())
WEAK_OPENERS = re.compile(
    r"^(responsible\s+for|worked\s+on|working\s+on|helped|assisted|involved\s+in|participated|"
    r"tasked\s+with|handled|duties\s+include|supported|was\s+part\s+of)\b", re.I)
METRIC_RE = re.compile(
    r"(?:[$₹€£]\s?\d)|(?<![A-Za-z\d.])\d[\d,]*(?:\.\d+)?\s?"
    r"(?:%|x\b|k\b|m\b|mn\b|bn\b|cr\b|lakh|lpa|ms\b|s\b|\+|\s?(?:percent|users|customers|clients|"
    r"requests|hours|hrs|days|weeks|minutes|mins|seconds|ms|tickets|bugs|teams|engineers|people|"
    r"members|services|microservices|screens|pages|records|rows|reports|dashboards|stores|"
    r"countries|cities|languages|apps|models|pipelines|tests|releases))|"
    r"\b(?:doubled|tripled|halved|quadrupled)\b", re.I)
_NUMBER_RE = re.compile(r"(?<![A-Za-z\d.])\d[\d,]*(?:\.\d+)?(?![\d])")
_YEAR_ONLY_RE = re.compile(r"^(?:19|20)\d{2}$")
METHOD_RE = re.compile(r"\b(by|using|with|through|via|leveraging|built on)\b", re.I)
PRONOUN_RE = re.compile(r"\b(I|me|my|mine|we|our|ours|us|you|your)\b")
PERSONAL_DETAILS_RE = re.compile(
    r"\b(date\s+of\s+birth|d\.?o\.?b\.?|marital\s+status|father'?s\s+name|declaration|religion|"
    r"passport\s+no)\b", re.I)
PLACEHOLDER_RE = re.compile(r"\b(XXX+|TODO|TBD|Lorem|ipsum|undefined|NaN)\b|\[(?:company|role|x%?|metric)\]|_{4,}|【.*?】")
BUZZWORDS_RE = re.compile(
    r"\b(team player|detail[\s\-]oriented|results[\s\-]driven|hard[\s\-]?working|go[\s\-]getter|"
    r"synergy|proven track record|self[\s\-]starter|think outside the box|dynamic|passionate|"
    r"successfully|effectively|efficiently|seamlessly|various|several|cutting[\s\-]edge|"
    r"best[\s\-]in[\s\-]class|world[\s\-]class|excellent communication|quick learner)\b", re.I)
FILLER_SKILLS_RE = re.compile(
    r"\b(ms\s*word|ms\s*office|microsoft\s+word|powerpoint|internet|email|typing|"
    r"excellent communication|team player|hard[\s\-]?working|quick learner|leadership)\b", re.I)
RATING_RE = re.compile(
    r"\b(expert|advanced|intermediate|beginner|basic knowledge)\b|\d+\s*/\s*(?:5|10)\b|"
    r"\b\d{2,3}\s*%|[★☆●○■□█]{2,}", re.I)
TABLE_LINE_RE = re.compile(r"^\s*\|.*\|\s*$")
LAYOUT_CHARS_RE = re.compile(r"[█▓▒░]")
GARBLED_RE = re.compile(r"[�-\x00-\x08\x0b\x0e-\x1f]|\(cid:\d+\)")
CODING_PROFILE_RE = re.compile(r"\b(leetcode|codeforces|hackerrank|kaggle|codechef|hackerearth)\b", re.I)
FREE_MAIL = ("gmail", "yahoo", "outlook", "hotmail", "icloud", "proton", "protonmail", "zoho",
             "rediffmail", "aol", "gmx", "yandex", "example", "fastmail", "live", "me")


@dataclass(frozen=True)
class Context:
    text: str
    parsed: sections.ParsedResume
    bullets: tuple[str, ...]
    entries: tuple[sections.Entry, ...]
    months: int
    seniority: str
    words: int
    pages: int
    estimated_pages: bool
    kind: str = "md"
    image_only: bool = False
    header_footer: str = ""
    tables: int = 0
    images: int = 0
    contact: dict = field(default_factory=dict)


def _check(check_id: str, category: str, name: str, maximum: float, ratio: float,
           detail: str, fix: str | None) -> dict:
    ratio = max(0.0, min(1.0, ratio))
    points = round(maximum * ratio, 1)
    passed = ratio >= 0.999
    return {"id": check_id, "category": category, "name": name, "points": points,
            "max": maximum, "passed": passed, "detail": detail,
            "fix": None if passed else fix, "judged": False, "provisional": check_id in JUDGED}


# --------------------------------------------------------------------- context


def seniority_for(months: int) -> str:
    if months < FRESHER_MONTHS:
        return "fresher"
    return "mid" if months <= MID_MONTHS else "senior"


def build_context(text: str, document: Any = None, today: date | None = None) -> Context:
    parsed = sections.parse(text)
    facts = extract.extract_facts(text, today=today)
    months = int(facts.get("experience.total_months") or 0)
    words = len(re.findall(r"[A-Za-z0-9][\w+#.'/-]*", text))
    doc_pages = getattr(document, "pages", None)
    pages = doc_pages or max(1, math.ceil(words / WORDS_PER_PAGE))
    contact = {key: facts.get(key) for key in (
        "identity.name", "contact.email", "contact.phone", "location.current_city",
        "links.linkedin", "links.github", "links.portfolio", "experience.current_company")}
    return Context(
        text=text, parsed=parsed, bullets=tuple(sections.evidence_bullets(parsed)),
        entries=tuple(sections.experience_entries(parsed, today)), months=months,
        seniority=seniority_for(months), words=words, pages=pages, estimated_pages=doc_pages is None,
        kind=getattr(document, "kind", "md"), image_only=bool(getattr(document, "image_only", False)),
        header_footer=getattr(document, "header_footer_text", "") or "",
        tables=int(getattr(document, "tables", 0) or 0), images=int(getattr(document, "images", 0) or 0),
        contact=contact,
    )


def gate(ctx: Context) -> dict:
    """Parse gate: image-only file, < 300 chars of text, or contact only in header/footer."""
    reasons = []
    if ctx.image_only:
        reasons.append("the file has no selectable text (image-only PDF)")
    if len(ctx.text.strip()) < MIN_TEXT_CHARS:
        reasons.append(f"only {len(ctx.text.strip())} characters of text were extracted (< {MIN_TEXT_CHARS})")
    hidden = _contact_only_in_header(ctx)
    if hidden:
        reasons.append(f"{' and '.join(hidden)} appear only in the page header/footer")
    return {"passed": not reasons, "reasons": reasons, "cap": None if not reasons else GATE_CAP}


def _contact_only_in_header(ctx: Context) -> list[str]:
    hidden = []
    if ctx.header_footer:
        if extract.find_email(ctx.header_footer) and not extract.find_email(ctx.text):
            hidden.append("email")
        if extract.find_phone(ctx.header_footer) and not extract.find_phone(ctx.text):
            hidden.append("phone")
    return hidden


# ---------------------------------------------------------------- A. parsing


def ats_checks(ctx: Context) -> list[dict]:
    chars = len(ctx.text.strip())
    extractable = 0.0 if ctx.image_only or chars < MIN_TEXT_CHARS else 1.0
    in_body = (0.5 if extract.find_email(ctx.text) else 0) + (0.5 if extract.find_phone(ctx.text) else 0)
    required = {"education", "skills"} | ({"experience"} if ctx.seniority != "fresher" else set())
    found = set(ctx.parsed.order())
    if ctx.seniority == "fresher" and ({"experience", "projects"} & found):
        found = found | {"experience"}
        required = required | {"experience"}
    heading_ratio = len(required & found) / len(required)
    garbled = len(GARBLED_RE.findall(ctx.text)) / max(1, len(ctx.text))
    layout = layout_problems(ctx)
    return [
        _check("A1", "ats", "Text is extractable", 5, extractable, f"{chars} characters extracted",
               "Export a text-based PDF or DOCX (not a scan or image); check you can select and copy the text."),
        _check("A2", "ats", "Email and phone in the body", 3, in_body,
               "email and phone found in body text" if in_body == 1 else "email or phone missing from body text",
               "Put email and phone as plain text at the top of the page body, not in a header, footer or image."),
        _check("A3", "ats", "Conventional section headings", 3, heading_ratio,
               f"sections found: {', '.join(ctx.parsed.order()) or 'none'}",
               "Use standard headings: Summary (optional), Experience, Projects, Education, Skills."),
        _check("A4", "ats", "Clean text round-trip", 2, 1.0 if garbled < GARBLED_LIMIT else 0.0,
               f"{garbled:.1%} garbled characters",
               "Re-export with standard fonts; garbled characters mean the ATS reads gibberish."),
        _check("A5", "ats", "Single column, no tables, images or skill bars", 2, 0.0 if layout else 1.0,
               "; ".join(layout) or "no layout risks found",
               "Use one column of plain text; remove tables, text boxes, images, icons and skill bars."),
    ]


def layout_problems(ctx: Context) -> list[str]:
    problems = []
    table_lines = sum(1 for line in ctx.text.splitlines() if TABLE_LINE_RE.match(line))
    if ctx.tables or table_lines >= 2:
        problems.append(f"{ctx.tables or 1} table(s)")
    if ctx.images:
        problems.append(f"{ctx.images} image(s)")
    if LAYOUT_CHARS_RE.search(ctx.text):
        problems.append("skill bars or block graphics")
    return problems


# -------------------------------------------------------------- B. structure


def structure_checks(ctx: Context) -> list[dict]:
    low, high, max_pages = LENGTH_LIMITS[ctx.seniority]
    return [
        _check("B1", "structure", "Length fits seniority", 4, _length_ratio(ctx, low, high, max_pages),
               f"{ctx.words} words, {ctx.pages} page(s){' (estimated)' if ctx.estimated_pages else ''}; "
               f"target {low}-{high} words, <= {max_pages} page(s) for {ctx.seniority}",
               _length_fix(ctx, low, high, max_pages)),
        *_date_checks(ctx),
        _check("B3", "structure", "Experience before Education", 2, _order_ratio(ctx),
               f"section order: {', '.join(ctx.parsed.order()) or 'none'}",
               "Move Experience above Education (freshers may lead with Education)."),
        _check("B4", "structure", "No personal details", 1, 0.0 if PERSONAL_DETAILS_RE.search(ctx.text) else 1.0,
               "personal details found" if PERSONAL_DETAILS_RE.search(ctx.text) else "none found",
               "Remove date of birth, marital status, father's name and any 'Declaration' section."),
    ]


def _length_fix(ctx: Context, low: int, high: int, max_pages: int) -> str:
    if ctx.words < low:
        return (f"Expand to {low}-{high} words: add 3-5 bullets for recent roles and a project, "
                "using only work you really did.")
    return (f"Trim to {low}-{high} words and {max_pages} page(s): keep the strongest bullets per role "
            "and cut older or less relevant detail.")


def _length_ratio(ctx: Context, low: int, high: int, max_pages: int) -> float:
    if ctx.pages > max_pages and not ctx.estimated_pages:
        return 0.0
    if low <= ctx.words <= high:
        return 1.0
    near_low, near_high = low * (1 - LENGTH_TOLERANCE), high * (1 + LENGTH_TOLERANCE)
    return 0.5 if near_low <= ctx.words <= near_high else 0.0


def _date_checks(ctx: Context) -> list[dict]:
    entries = ctx.entries
    if not entries:
        ratio = 1.0 if ctx.seniority == "fresher" else 0.0
        return [_check("B2", "structure", "Dated, reverse-chronological roles", 3, ratio,
                       "no experience entries found",
                       "Add an Experience section with title, company and start-end dates per role.")]
    dated = [entry for entry in entries if entry.start]
    starts = [entry.start for entry in dated]
    ordered = starts == sorted(starts, reverse=True)
    styles = {entry.date_style for entry in dated}
    ratio = (len(dated) / len(entries) + (1 if ordered else 0) + (1 if len(styles) <= 1 else 0)) / 3
    detail = (f"{len(dated)}/{len(entries)} roles dated; "
              f"{'reverse-chronological' if ordered else 'not reverse-chronological'}; "
              f"date styles: {', '.join(sorted(s for s in styles if s)) or 'none'}")
    return [_check("B2", "structure", "Dated, reverse-chronological roles", 3, ratio, detail,
                   "Give every role a start-end date in one format (e.g. 'Jan 2022 - Present'), "
                   "newest first, and add a one-line note for any long gap.")]


def _order_ratio(ctx: Context) -> float:
    order = ctx.parsed.order()
    if ctx.seniority == "fresher" or "experience" not in order:
        return 1.0 if ctx.seniority == "fresher" or "education" not in order else 0.0
    if "education" not in order:
        return 1.0
    return 1.0 if order.index("experience") < order.index("education") else 0.0


# ---------------------------------------------------------------- C. contact


def contact_checks(ctx: Context) -> list[dict]:
    keys = ("identity.name", "contact.email", "contact.phone", "location.current_city")
    present = [key.split(".")[1] for key in keys if ctx.contact.get(key)]
    links = (0.5 if ctx.contact.get("links.linkedin") else 0) + \
        (0.5 if ctx.contact.get("links.github") or ctx.contact.get("links.portfolio") else 0)
    work_email = _is_work_email(ctx.contact.get("contact.email"), ctx.contact.get("experience.current_company"))
    return [
        _check("C1", "contact", "Name, email, phone, city", 2, len(present) / len(keys),
               f"found: {', '.join(present) or 'none'}",
               "Show full name, a personal email, a phone number and your city at the top."),
        _check("C2", "contact", "LinkedIn plus GitHub or portfolio", 2, links,
               f"linkedin={'yes' if ctx.contact.get('links.linkedin') else 'no'}, github/portfolio="
               f"{'yes' if ctx.contact.get('links.github') or ctx.contact.get('links.portfolio') else 'no'}",
               "Add your LinkedIn URL and, for engineering and data roles, a GitHub or portfolio link."),
        _check("C3", "contact", "Personal (not current-employer) email", 1, 0.0 if work_email else 1.0,
               "email domain matches the current employer" if work_email else "ok",
               "Use a personal email address, not your current employer's."),
    ]


def _is_work_email(email: str | None, company: str | None) -> bool:
    if not email or not company or "@" not in email:
        return False
    label = email.split("@", 1)[1].split(".")[0].lower()
    if label in FREE_MAIL:
        return False
    squashed = re.sub(r"[^a-z0-9]", "", company.lower())
    first = re.sub(r"[^a-z0-9]", "", company.lower().split()[0]) if company.split() else ""
    return bool(label) and (label in squashed or (first and first in label))


# ----------------------------------------------------------------- D. impact


def has_metric(text: str) -> bool:
    if METRIC_RE.search(text):
        return True
    return any(not _YEAR_ONLY_RE.match(n.replace(",", "")) for n in _NUMBER_RE.findall(text))


def first_word(text: str) -> str:
    found = re.match(r"[*_\s]*([A-Za-z][A-Za-z\-']*)", text)
    return found.group(1).lower() if found else ""


def is_verb_first(text: str) -> bool:
    if WEAK_OPENERS.match(text.strip("*_ ")):
        return False
    word = first_word(text)
    return word in ACTION_VERBS or (len(word) > 4 and word.endswith(("ed", "ised", "ized")))


def bullet_stats(ctx: Context) -> dict:
    bullets = ctx.bullets
    total = len(bullets)
    lengths = [len(item.split()) for item in bullets]
    return {
        "bullets": total,
        "quantified": sum(1 for item in bullets if has_metric(item)),
        "verb_first": sum(1 for item in bullets if is_verb_first(item)),
        "weak_openers": [item for item in bullets if WEAK_OPENERS.match(item.strip("*_ "))],
        "xyz": sum(1 for item in bullets if is_verb_first(item) and has_metric(item) and METHOD_RE.search(item)),
        "concise": sum(1 for n in lengths if MIN_BULLET_WORDS <= n <= MAX_BULLET_WORDS),
        "pronouns": PRONOUN_RE.findall("\n".join(bullets) + "\n" + ctx.parsed.section_text("summary")),
    }


def impact_checks(ctx: Context) -> list[dict]:
    stats = bullet_stats(ctx)
    total = max(1, stats["bullets"])
    if not stats["bullets"]:
        return _no_bullet_checks()
    quant_target = QUANT_TARGET[ctx.seniority]
    verb_ratio = min(1.0, (stats["verb_first"] / total) / VERB_TARGET)
    verb_ratio *= 1.0 if not stats["weak_openers"] else 0.6
    pronoun_ratio = 1.0 - 0.34 * len(stats["pronouns"])
    return [
        _check("D1", "impact", "Quantified bullets", 8, (stats["quantified"] / total) / quant_target,
               f"{stats['quantified']}/{stats['bullets']} bullets carry a number (target {quant_target:.0%})",
               "Add a real measure (%, time, money, users, scale) where you have one, e.g. "
               "'cut load time by [X%]'. Never invent a number; ask yourself what changed and by how much."),
        _check("D2", "impact", "Bullets start with an action verb", 5, verb_ratio,
               f"{stats['verb_first']}/{stats['bullets']} verb-first; weak openers: {len(stats['weak_openers'])}",
               "Start each bullet with a strong past-tense verb (built, cut, shipped) and drop "
               "'Responsible for', 'Worked on' and 'Helped'."),
        _check("D3", "impact", "Impact quality (XYZ: result, measure, method)", 5,
               (stats["xyz"] / total) / XYZ_TARGET,
               f"provisional: {stats['xyz']}/{stats['bullets']} bullets show action + measure + method",
               "Rewrite the top bullets as 'Accomplished X, measured by Y, by doing Z'."),
        _check("D4", "impact", "Concise bullets, 3-5 for recent roles", 4, _concision_ratio(ctx, stats),
               f"{stats['concise']}/{stats['bullets']} bullets are {MIN_BULLET_WORDS}-{MAX_BULLET_WORDS} words; "
               f"recent-role bullet counts: {_recent_counts(ctx)}",
               "Keep 3-5 bullets for each recent role and 1-3 for older ones, each at most two lines, "
               "strongest first."),
        _check("D5", "impact", "No personal pronouns", 3, pronoun_ratio,
               f"pronouns found: {', '.join(sorted(set(stats['pronouns']))) or 'none'}",
               "Remove I, me, my, we and our from the resume; start bullets with the verb."),
    ]


def _no_bullet_checks() -> list[dict]:
    fix = "Write 3-5 bullets per recent role and project: action verb, what you did, measurable result."
    specs = (("D1", "Quantified bullets", 8), ("D2", "Bullets start with an action verb", 5),
             ("D3", "Impact quality (XYZ: result, measure, method)", 5),
             ("D4", "Concise bullets, 3-5 for recent roles", 4), ("D5", "No personal pronouns", 3))
    return [_check(cid, "impact", name, pts, 0.0, "no bullets found in Experience or Projects", fix)
            for cid, name, pts in specs]


def _recent_counts(ctx: Context) -> list[int]:
    return [len(entry.bullets) for entry in ctx.entries[:RECENT_ROLES]]


def _concision_ratio(ctx: Context, stats: dict) -> float:
    length_part = min(1.0, (stats["concise"] / max(1, stats["bullets"])) / CONCISE_TARGET)
    counts = _recent_counts(ctx)
    count_part = (sum(1 for n in counts if RECENT_MIN <= n <= RECENT_MAX) / len(counts)) if counts else 1.0
    return (length_part + count_part) / 2


# ----------------------------------------------------------------- E. skills


def skills_checks(ctx: Context) -> list[dict]:
    section = ctx.parsed.section("skills")
    if section is None:
        return _no_skills_checks()
    listed = [term for term in extract.skills_in(section.text) if term not in jdmatch.SOFT_SKILLS]
    evidence_text = ctx.parsed.section_text("experience", "projects")
    evidenced = [term for term in listed if jdmatch.count_term(term, evidence_text)]
    items = [item for line in section.lines for item in re.split(r"[,;|]", sections.strip_bullet(line))]
    compact = len(section.lines) <= SKILLS_MAX_LINES and len(items) <= SKILLS_MAX_ITEMS
    filler = FILLER_SKILLS_RE.findall(section.text) + [m.group(0) for m in RATING_RE.finditer(section.text)]
    unproven = [term for term in listed if term not in evidenced]
    return [
        _check("E1", "skills", "Compact grouped skills block", 4, 0.5 + (0.5 if compact else 0),
               f"{len(section.lines)} lines, {len(items)} items",
               f"Group skills into about 5 'Label: items' rows (at most {SKILLS_MAX_LINES} rows); "
               "only skills you can discuss in depth."),
        _check("E2", "skills", "Listed skills are evidenced in bullets", 4,
               (len(evidenced) / max(1, len(listed))) / EVIDENCE_TARGET if listed else 0.0,
               f"{len(evidenced)}/{len(listed)} listed skills appear in Experience or Projects",
               "Show the unproven skills in a bullet where you really used them, or remove them: "
               + ", ".join(unproven[:6])),
        _check("E3", "skills", "No filler or self-ratings", 2, 0.0 if filler else 1.0,
               f"found: {', '.join(sorted({str(f).strip() for f in filler})) or 'none'}",
               "Remove office basics, soft-skill claims and ratings (stars, %, 'Expert') from Skills."),
    ]


def _no_skills_checks() -> list[dict]:
    fix = "Add a compact Skills section of about 5 'Label: items' rows (e.g. 'Languages: Python, SQL')."
    return [
        _check("E1", "skills", "Compact grouped skills block", 4, 0.0, "no Skills section", fix),
        _check("E2", "skills", "Listed skills are evidenced in bullets", 4, 0.0, "no Skills section", fix),
        _check("E3", "skills", "No filler or self-ratings", 2, 1.0, "no Skills section", None),
    ]


# --------------------------------------------------------------- F. JD match


def jd_checks(ctx: Context, jd: dict) -> tuple[list[dict], dict]:
    result = jdmatch.score(ctx.text, jd)
    value = result["score"]
    missing = [item["term"] for item in result["missing"] if item["type"] in ("required", "title")]
    stuffed = [item["term"] for item in result["terms"] if item["where"] == "stuffed"]
    required = [item for item in result["terms"] if item["type"] == "required"]
    covered = sum(1 for item in required if item["m"] > 0)
    detail = (f"JD match {value if value is not None else 'n/a'}/100; required covered "
              f"{covered}/{len(required)}; missing: {', '.join(missing[:8]) or 'none'}")
    if stuffed:
        detail += f"; stuffing suspected: {', '.join(stuffed)}"
    fix = ("Where it is true, show these JD terms in a bullet with context: " + ", ".join(missing[:6])
           + ". Do not add skills you have not used.")
    ratio = (value or 0) / 100 if value is not None else 0.5
    return [_check("F1", "jd", "JD match (weighted term coverage)", 20, ratio, detail, fix)], result


# ----------------------------------------------------------------- G. extras


def extras_checks(ctx: Context) -> list[dict]:
    projects = sections.entries(ctx.parsed.section("projects"))
    edu = extract.education_facts(ctx.parsed).get("education.entries") or []
    first = edu[0] if edu else {}
    edu_ratio = sum(1 for key in ("degree", "institution", "year") if first.get(key)) / 3
    extras = {"certifications", "awards", "publications"} & set(ctx.parsed.order())
    coding = CODING_PROFILE_RE.search(ctx.text)
    return [
        _check("G1", "extras", "Projects with stack, link and outcome", 5, _projects_ratio(ctx, projects),
               f"{len(projects)} project(s); seniority {ctx.seniority}",
               "Add 2-3 projects, each with its tech stack, a working link (GitHub or demo) and a real outcome."
               if ctx.seniority == "fresher" else
               "Add a project with a link and outcome if it shows skills your roles do not."),
        _check("G2", "extras", "Education: degree, institution, year", 3, edu_ratio,
               f"found: {', '.join(k for k in ('degree', 'institution', 'year') if first.get(k)) or 'none'}",
               "List degree, institution and graduation year on one line; add CGPA only if strong."),
        _check("G3", "extras", "Certifications, awards or coding profiles", 2,
               1.0 if extras or coding else 0.0,
               f"found: {', '.join(sorted(extras)) or ('coding profile' if coding else 'none')}",
               "Add relevant certifications, awards or coding-profile links if you have them (optional)."),
    ]


def _projects_ratio(ctx: Context, projects: list[sections.Entry]) -> float:
    if not projects:
        return {"fresher": 0.0, "mid": 0.6, "senior": 1.0}[ctx.seniority]
    target = 2 if ctx.seniority == "fresher" else 1
    linked = any(extract.SITE_RE.search(" ".join(p.header + p.bullets)) or
                 "github.com" in " ".join(p.header + p.bullets).lower() for p in projects)
    outcome = any(has_metric(" ".join(p.bullets)) for p in projects)
    return min(len(projects), target) / target * 0.4 + (0.4 if linked else 0) + (0.2 if outcome else 0)


# --------------------------------------------------------------- H. language


def language_checks(ctx: Context) -> list[dict]:
    placeholders = [m.group(0) for m in PLACEHOLDER_RE.finditer(ctx.text)]
    seen: set[str] = set()
    duplicates = []
    for item in ctx.bullets:
        key = re.sub(r"\W+", " ", item.lower()).strip()
        if key in seen:
            duplicates.append(item)
        seen.add(key)
    problems = len(placeholders) + len(duplicates)
    buzz = [m.group(0) for m in BUZZWORDS_RE.finditer(ctx.text)]
    buzz_ratio = 1.0 if not buzz else (0.5 if len(buzz) <= 2 else 0.0)
    return [
        _check("H1", "language", "Spelling, placeholders and duplicates", 3, 1.0 - 0.5 * problems,
               f"provisional: placeholders {placeholders[:5] or 'none'}; duplicate bullets {len(duplicates)}",
               "Remove leftover placeholders (XXX, TODO, [company]) and repeated bullets; spell-check."),
        _check("H2", "language", "No buzzwords, adverbs or generic AI wording", 2, buzz_ratio,
               f"provisional: buzzwords/adverbs found: {', '.join(sorted(set(b.lower() for b in buzz))) or 'none'}",
               "Replace clichés and adverbs ('successfully', 'results-driven') with the specific evidence."),
    ]


# -------------------------------------------------------------- judgments


def normalise_judgments(raw: Any) -> dict[str, dict]:
    """Validate --judgments: {"D3"|"impact_quality": score | {"score", "note", "fix"}}."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValidationError("--judgments must be a JSON object such as {\"D3\": {\"score\": 4}}")
    clean = {}
    for key, value in raw.items():
        check_id = JUDGMENT_ALIASES.get(key, key)
        if check_id not in JUDGED:
            raise ValidationError(f"unknown judgment {key!r}: use {', '.join([*JUDGED, *JUDGMENT_ALIASES])}")
        entry = value if isinstance(value, dict) else {"score": value}
        score = entry.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= JUDGED[check_id]:
            raise ValidationError(f"judgment {key}: score must be a number from 0 to {JUDGED[check_id]:g}")
        clean[check_id] = {"score": float(score), "note": str(entry.get("note") or ""),
                           "fix": str(entry.get("fix") or "") or None}
    return clean


def apply_judgments(checks: list[dict], judgments: dict[str, dict]) -> list[dict]:
    out = []
    for check in checks:
        judged = judgments.get(check["id"])
        if judged is None:
            out.append(check)
            continue
        passed = judged["score"] >= check["max"]
        out.append({**check, "points": round(judged["score"], 1), "passed": passed, "judged": True,
                    "provisional": False, "detail": judged["note"] or "model judgment",
                    "fix": None if passed else (judged["fix"] or check["fix"])})
    return out


# ------------------------------------------------------------------ totals


def band_for(total: float) -> str:
    return next(label for floor, label in BANDS if total >= floor)


def _category_totals(checks: list[dict], include_jd: bool) -> list[dict]:
    totals = []
    for cat_id, name, maximum in CATEGORIES:
        if cat_id == "jd" and not include_jd:
            continue
        points = round(sum(c["points"] for c in checks if c["category"] == cat_id), 1)
        totals.append({"id": cat_id, "name": name, "points": points, "max": maximum})
    return totals


def top_fixes(checks: list[dict], gate_result: dict, limit: int = TOP_FIXES) -> list[dict]:
    fixes = [{"id": "GATE", "fix": "Fix parsing first: " + "; ".join(gate_result["reasons"]),
              "gain": None, "category": "gate"}] if not gate_result["passed"] else []
    failing = [c for c in checks if not c["passed"] and c["fix"]]
    failing.sort(key=lambda c: -(c["max"] - c["points"]))
    fixes += [{"id": c["id"], "fix": c["fix"], "gain": round(c["max"] - c["points"], 1),
               "category": c["category"]} for c in failing]
    return fixes[:limit]


def score_resume(text: str, *, document: Any = None, jd: dict | None = None,
                 judgments: Any = None, today: date | None = None) -> dict:
    """Score resume text against the 100-point rubric (see module docstring)."""
    clean_judgments = normalise_judgments(judgments)
    ctx = build_context(text or "", document, today)
    checks = [*ats_checks(ctx), *structure_checks(ctx), *contact_checks(ctx), *impact_checks(ctx),
              *skills_checks(ctx), *extras_checks(ctx), *language_checks(ctx)]
    jd_result = None
    if jd is not None:
        jd_list, jd_result = jd_checks(ctx, jd)
        checks += jd_list
    checks = apply_judgments(checks, clean_judgments)
    gate_result = gate(ctx)
    max_points = 100 if jd is not None else 80
    raw = round(sum(c["points"] for c in checks), 1)
    total = round(100.0 * raw / max_points, 1)
    capped = not gate_result["passed"] and total > GATE_CAP
    total = min(total, GATE_CAP) if not gate_result["passed"] else total
    order = {cat_id: index for index, (cat_id, _, _) in enumerate(CATEGORIES)}
    checks.sort(key=lambda c: (order[c["category"]], c["id"]))
    return {
        "total": total, "band": band_for(total), "raw_points": raw, "max_points": max_points,
        "jd_included": jd is not None, "gate": gate_result, "capped": capped,
        "seniority": ctx.seniority, "experience_months": ctx.months,
        "categories": _category_totals(checks, jd is not None), "checks": checks,
        "judgments_pending": [c["id"] for c in checks if c["provisional"]],
        "top_fixes": top_fixes(checks, gate_result),
        "stats": {**{k: v for k, v in bullet_stats(ctx).items() if k not in ("weak_openers", "pronouns")},
                  "words": ctx.words, "pages": ctx.pages, "sections": ctx.parsed.order()},
        "jd_match": jd_result,
    }
