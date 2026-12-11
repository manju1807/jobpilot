"""`report weekly [--week YYYY-Www]`: write <workspace>/reports/weekly-YYYY-Www.md (package D)."""

from __future__ import annotations

from .. import audit, db, paths
from ..fsutil import write_text_atomic
from ..cli import group_parser
from ..output import Result
from ..tracker import weekly as weekly_report

REPORTS_DIR = "reports"


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "report", "weekly review reports")
    weekly = verbs.add_parser("weekly", help="write the weekly review report")
    weekly.add_argument("--week", help="ISO week such as 2026-W07 (default: this week)")
    weekly.set_defaults(func=cmd_weekly)


def cmd_weekly(args) -> Result:
    conn = db.connect()
    try:
        data = weekly_report.weekly(conn, args.week)
    finally:
        conn.close()
    path = paths.workspace_dir() / REPORTS_DIR / f"weekly-{data['week']}.md"
    write_text_atomic(path, weekly_report.render_markdown(data), newline="\n")
    audit.log("report.weekly", str(path), details={"week": data["week"], "sent": data["sent"]})
    star = data["north_star"]
    text = (
        f"Wrote {path}\n"
        f"Week {data['week']}: {data['sent']} sent, {len(data['follow_ups_due'])} follow-ups due, "
        f"{star['this_week']} qualified interviews (previous week {star['previous_week']})."
    )
    return Result(data={"path": str(path), "report": data}, text=text)
