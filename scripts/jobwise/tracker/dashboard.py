"""The offline HTML dashboard (`report dashboard`).

`gather(conn)` collects the numbers from the database, reusing the funnel and
weekly-report helpers; `render_html(data)` turns them into one self-contained HTML
page: inline CSS and inline SVG only, no scripts, fonts or network requests.

Every value read from the database is untrusted and is HTML-escaped. Notes, contact
details, URLs and job descriptions are never included.
"""

from __future__ import annotations

import html
import sqlite3
from datetime import date, datetime, timedelta

from .. import db
from . import analytics, dates, layout, weekly

OPEN_JOB_STATUSES = ("new", "shortlisted")
BEST_JOBS_LIMIT = 10
UPCOMING_DAYS = 7
PERCENT = 100
MISSING = "-"
TIME_FORMAT = "%Y-%m-%d %H:%M"

EMPTY_APPLICATIONS = (
    "No applications yet: type /jobwise:import to bring in your tracker, "
    "or /jobwise:job-search to find jobs to apply to."
)
EMPTY_FOLLOW_UPS = (
    "No follow-ups due. Log applications with /jobwise:track and Jobwise "
    "sets a follow-up date a week later."
)
EMPTY_INTERVIEWS = (
    "No interviews in the next 7 days. When one is scheduled, add it with "
    "/jobwise:interview so you can prepare."
)
EMPTY_JOBS = (
    "No open jobs saved: type /jobwise:job-intake to save a job, "
    "or /jobwise:job-search to find some."
)
EMPTY_NOT_SENT = (
    "Nothing sent yet: your applications are all marked To apply. "
    "When you apply, update them with /jobwise:track."
)
UNASSESSED_HINT = "Jobs without a fit band have not been scored yet: type /jobwise:job-fit to score them."

_BEST_JOBS_SQL = (
    "SELECT j.id, j.company, j.title, j.location, j.status, a.fit_band, a.fit_score, a.scam_risk "
    "FROM jobs j LEFT JOIN assessments a ON a.id = "
    "(SELECT MAX(id) FROM assessments WHERE job_id = j.id) "
    "WHERE j.status IN (?, ?) "
    "ORDER BY a.fit_band IS NULL, a.fit_band DESC, a.fit_score DESC, j.id DESC LIMIT ?"
)


# ---------------------------------------------------------------- data


def gather(conn: sqlite3.Connection, today: date | None = None) -> dict:
    """Collect everything the dashboard shows as a plain, JSON-friendly dict."""
    day = today or dates.today()
    apps = analytics.load_applications(conn)
    funnel = _funnel(apps, _viewed_ids(conn))
    return {
        "generated": day.isoformat(),
        "counts": _counts(conn, funnel),
        "funnel": funnel,
        "by_channel": _channels(apps),
        "follow_ups_due": _follow_ups(apps, day),
        "interviews_soon": _interviews_soon(conn, day),
        "best_jobs": _best_jobs(conn),
        "applications_total": len(apps),
    }


def _viewed_ids(conn: sqlite3.Connection) -> set[int]:
    return {app_id for app_id, reached in analytics.status_history(conn).items() if "viewed" in reached}


def _funnel(apps: list[dict], viewed_ids: set[int]) -> list[dict]:
    """Applied, viewed or responded, interview, offer; rates relative to applied."""
    sent = [app for app in apps if app["sent"]]
    seen = [app for app in sent
            if app["responded"] or app["status"] == "viewed" or app["id"] in viewed_ids]
    stages = (
        ("applied", "Applied", len(sent)),
        ("responded", "Viewed or responded", len(seen)),
        ("interview", "Interview", sum(app["interviewed"] for app in apps)),
        ("offer", "Offer", sum(app["status"] == "offer" for app in apps)),
    )
    return [
        {"key": key, "label": label, "count": count, "rate": analytics.rate(count, len(sent))}
        for key, label, count in stages
    ]


def _counts(conn: sqlite3.Connection, funnel: list[dict]) -> dict[str, int]:
    rows = db.query("SELECT COUNT(*) AS n FROM jobs", conn=conn)
    apps = db.query("SELECT COUNT(*) AS n FROM applications", conn=conn)
    by_key = {stage["key"]: stage["count"] for stage in funnel}
    return {
        "saved_jobs": rows[0]["n"],
        "applications": apps[0]["n"],
        "interviews": by_key["interview"],
        "offers": by_key["offer"],
    }


def _channels(apps: list[dict]) -> list[dict]:
    return [
        {"channel": channel, "label": layout.channel_label(channel) or channel, **entry}
        for channel, entry in analytics.channel_breakdown(apps).items()
    ]


def _follow_ups(apps: list[dict], day: date) -> list[dict]:
    """Follow-ups due today or overdue, most overdue first."""
    due = weekly._follow_ups_due(apps, day)  # noqa: SLF001 - shared with the weekly report
    items = [
        {**item, "days_overdue": (day - dates.to_date(item["follow_up_date"])).days}
        for item in due
    ]
    return sorted(items, key=lambda item: (-item["days_overdue"], item["id"]))


def _interviews_soon(conn: sqlite3.Connection, day: date) -> list[dict]:
    end = day + timedelta(days=UPCOMING_DAYS)
    rows = weekly._interviews_scheduled(conn, day, end)  # noqa: SLF001 - shared with the weekly report
    return [
        {"id": row["id"], "application_id": row["application_id"], "stage": row["stage"],
         "scheduled_at": row["scheduled_at"], "company": row["company"], "title": row["title"]}
        for row in rows
    ]


def _best_jobs(conn: sqlite3.Connection) -> list[dict]:
    return db.query(_BEST_JOBS_SQL, (*OPEN_JOB_STATUSES, BEST_JOBS_LIMIT), conn=conn)


def section_counts(data: dict) -> dict:
    """Short summary of what each section holds (for the command's JSON result)."""
    return {
        "summary": dict(data["counts"]),
        "funnel": {stage["key"]: stage["count"] for stage in data["funnel"]},
        "by_channel": len(data["by_channel"]),
        "follow_ups_due": len(data["follow_ups_due"]),
        "interviews_next_7_days": len(data["interviews_soon"]),
        "best_open_jobs": len(data["best_jobs"]),
    }


# ---------------------------------------------------------------- formatting


def _esc(value) -> str:
    """HTML-escape any value; None and empty text become a dash."""
    if value is None or value == "":
        return MISSING
    return html.escape(str(value), quote=True)


def _pct(value: float | None) -> str:
    return MISSING if value is None else f"{value:.0%}"


def _band(value: float | None) -> str:
    return "Not assessed" if value is None else f"{value:.1f}"


def _local_when(stamp: str | None) -> str:
    """A stored UTC timestamp as local 'YYYY-MM-DD HH:MM'; other text unchanged."""
    text = str(stamp or "").strip()
    if len(text) <= len("YYYY-MM-DD"):
        return text
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    return moment.astimezone().strftime(TIME_FORMAT) if moment.tzinfo else moment.strftime(TIME_FORMAT)


def _job_name(company, title) -> str:
    return f"<strong>{_esc(company)}</strong><br><span class=\"muted\">{_esc(title)}</span>"


# ---------------------------------------------------------------- HTML

CSS = """
:root {
  color-scheme: light dark;
  --bg: #fbfbfa; --surface: #ffffff; --text: #1c1d1f; --muted: #5b5f66;
  --line: #e2e2de; --track: #ecece8; --accent: #2c5a85;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #15171a; --surface: #1c1f23; --text: #e9e9e6; --muted: #a4a8ae;
    --line: #2e3237; --track: #2a2d32; --accent: #86afd8;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
main { max-width: 64rem; margin: 0 auto; padding: 2rem 1.25rem 3rem; }
h1 { font-size: 1.6rem; line-height: 1.2; margin: 0 0 0.25rem; }
h2 { font-size: 1.15rem; margin: 0 0 0.75rem; }
p { margin: 0 0 0.75rem; }
.muted { color: var(--muted); }
.num, .stats dd, td.num, th.num { font-variant-numeric: tabular-nums; }
header { margin-bottom: 1.5rem; }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr));
  gap: 0.75rem; margin: 1rem 0 0; padding: 0; }
.stats div { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 0.75rem 1rem; }
.stats dt { color: var(--muted); font-size: 0.875rem; }
.stats dd { margin: 0; font-size: 1.75rem; font-weight: 600; }
section { background: var(--surface); border: 1px solid var(--line); border-radius: 8px;
  padding: 1.25rem; margin: 0 0 1rem; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(22rem, 1fr)); gap: 1rem; }
.grid section { margin: 0; }
table { width: 100%; border-collapse: collapse; font-size: 0.95rem; }
th, td { text-align: left; padding: 0.45rem 0.5rem; border-bottom: 1px solid var(--line); vertical-align: top; }
th { color: var(--muted); font-weight: 600; font-size: 0.85rem; }
tr:last-child td { border-bottom: 0; }
td.num, th.num { text-align: right; white-space: nowrap; }
td.bar { width: 45%; vertical-align: middle; }
svg.bar { display: block; width: 100%; height: 0.9rem; }
svg.bar .track { fill: var(--track); }
svg.bar .fill { fill: var(--accent); }
.risk-high { font-weight: 700; text-decoration: underline; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.empty { color: var(--muted); margin: 0; }
.hint { color: var(--muted); font-size: 0.875rem; margin: 0.75rem 0 0; }
footer { color: var(--muted); font-size: 0.85rem; margin-top: 1.5rem; }
@media print {
  :root { --bg: #ffffff; --surface: #ffffff; --text: #000000; --muted: #444444;
    --line: #bbbbbb; --track: #e6e6e6; --accent: #2c5a85; }
  body { font-size: 11pt; }
  main { max-width: none; padding: 0; }
  section, .stats div { break-inside: avoid; border-color: #bbbbbb; }
  svg.bar { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
}
"""


def render_html(data: dict) -> str:
    """The whole dashboard page for ``data`` from `gather`."""
    body = "\n".join((
        _header(data),
        _funnel_section(data),
        _channel_section(data),
        '<div class="grid">',
        _follow_up_section(data["follow_ups_due"]),
        _interview_section(data["interviews_soon"]),
        "</div>",
        _jobs_section(data["best_jobs"]),
        '<footer>Made by Jobwise from your local database. '
        'This file works offline and loads nothing from the internet.</footer>',
    ))
    return (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="color-scheme" content="light dark">\n'
        f"<title>Jobwise dashboard {_esc(data['generated'])}</title>\n"
        f"<style>{CSS}</style>\n</head>\n<body>\n<main>\n{body}\n</main>\n</body>\n</html>\n"
    )


def _section(section_id: str, title: str, content: str) -> str:
    return (f'<section id="{section_id}" aria-labelledby="{section_id}-title">\n'
            f'<h2 id="{section_id}-title">{title}</h2>\n{content}\n</section>')


def _empty(message: str) -> str:
    return f'<p class="empty">{_esc(message)}</p>'


def _table(headers: tuple[str, ...], rows: list[list[str]], numeric: frozenset[int] = frozenset()) -> str:
    """A table from pre-escaped cell HTML; columns in ``numeric`` are right-aligned."""
    def cls(index: int) -> str:
        return ' class="num"' if index in numeric else ""

    head = "".join(f'<th scope="col"{cls(i)}>{text}</th>' for i, text in enumerate(headers))
    body = "\n".join(
        "<tr>" + "".join(f"<td{cls(i)}>{cell}</td>" for i, cell in enumerate(row)) + "</tr>"
        for row in rows
    )
    return f"<table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{body}\n</tbody>\n</table>"


def _header(data: dict) -> str:
    counts = data["counts"]
    tiles = (
        ("Saved jobs", counts["saved_jobs"]),
        ("Applications", counts["applications"]),
        ("Interviews", counts["interviews"]),
        ("Offers", counts["offers"]),
    )
    items = "".join(f"<div><dt>{label}</dt><dd>{_esc(value)}</dd></div>" for label, value in tiles)
    return (
        "<header>\n<h1>Your job search</h1>\n"
        f'<p class="muted">Generated <time datetime="{_esc(data["generated"])}">'
        f'{_esc(data["generated"])}</time></p>\n'
        f'<dl class="stats">{items}</dl>\n</header>'
    )


def _bar(rate: float | None, label: str) -> str:
    width = round((rate or 0) * PERCENT, 1)
    return (
        f'<svg class="bar" viewBox="0 0 {PERCENT} 10" preserveAspectRatio="none" '
        f'role="img" aria-label="{_esc(label)}: {_pct(rate)} of applied">'
        f'<rect class="track" width="{PERCENT}" height="10" rx="2"/>'
        f'<rect class="fill" width="{width}" height="10" rx="2"/></svg>'
    )


def _no_sent_message(data: dict) -> str:
    return EMPTY_NOT_SENT if data["applications_total"] else EMPTY_APPLICATIONS


def _funnel_section(data: dict) -> str:
    if not data["funnel"][0]["count"]:
        return _section("funnel", "Funnel", _empty(_no_sent_message(data)))
    rows = [
        [_esc(stage["label"]), _bar(stage["rate"], stage["label"]),
         _esc(stage["count"]), _pct(stage["rate"])]
        for stage in data["funnel"]
    ]
    table = _table(("Stage", '<span class="sr">Share of applied</span>', "Count", "Of applied"),
                   rows, frozenset({2, 3}))
    # Bar cells take the spare width; they hold only our own SVG, never data.
    return _section("funnel", "Funnel", table.replace("<td><svg", '<td class="bar"><svg'))


def _channel_section(data: dict) -> str:
    if not data["by_channel"]:
        return _section("channels", "By channel", _empty(_no_sent_message(data)))
    rows = [
        [_esc(item["label"]), _esc(item["sent"]), _esc(item["responses"]),
         _esc(item["interviews"]), _pct(item["response_rate"])]
        for item in data["by_channel"]
    ]
    headers = ("Channel", "Applications", "Responses", "Interviews", "Response rate")
    return _section("channels", "By channel", _table(headers, rows, frozenset({1, 2, 3, 4})))


def _follow_up_section(items: list[dict]) -> str:
    title = "Follow-ups due"
    if not items:
        return _section("follow-ups", title, _empty(EMPTY_FOLLOW_UPS))
    rows = [
        [_job_name(item["company"], item["title"]),
         _esc(layout.STATUS_LABELS.get(item["status"], item["status"])),
         _esc(item["follow_up_date"]),
         _overdue(item["days_overdue"])]
        for item in items
    ]
    return _section("follow-ups", title, _table(("Job", "Status", "Due", "Overdue"), rows, frozenset({3})))


def _overdue(days: int) -> str:
    if days <= 0:
        return "Due today"
    return "1 day" if days == 1 else f"{days} days"


def _interview_section(items: list[dict]) -> str:
    title = "Interviews in the next 7 days"
    if not items:
        return _section("interviews", title, _empty(EMPTY_INTERVIEWS))
    rows = [
        [_esc(_local_when(item["scheduled_at"])), _job_name(item["company"], item["title"]),
         _esc(item["stage"])]
        for item in items
    ]
    return _section("interviews", title, _table(("When", "Job", "Stage"), rows))


def _risk(value: str | None) -> str:
    if value is None:
        return MISSING
    label = _esc(str(value).capitalize())
    return f'<span class="risk-high">{label}</span>' if value == "high" else label


def _jobs_section(jobs: list[dict]) -> str:
    title = "Best open jobs"
    if not jobs:
        return _section("best-jobs", title, _empty(EMPTY_JOBS))
    rows = [
        [_job_name(job["company"], job["title"]), _esc(job["location"]),
         _esc(str(job["status"]).capitalize()), _esc(_band(job["fit_band"])), _risk(job["scam_risk"])]
        for job in jobs
    ]
    table = _table(("Job", "Location", "Status", "Fit band", "Scam risk"), rows, frozenset({3}))
    hint = f'\n<p class="hint">{_esc(UNASSESSED_HINT)}</p>' if any(j["fit_band"] is None for j in jobs) else ""
    intro = '<p class="muted">Top open jobs (new or shortlisted) by latest fit band, 1 to 5.</p>\n'
    return _section("best-jobs", title, intro + table + hint)
