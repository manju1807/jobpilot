"""Reports written to <workspace>/reports/.

* `report weekly [--week YYYY-Www]`: weekly-YYYY-Www.md (package D).
* `report dashboard [--out PATH]`: dashboard.html, one offline HTML page.
"""

from __future__ import annotations

from pathlib import Path

from .. import audit, db, paths
from ..fsutil import write_text_atomic
from ..cli import group_parser
from ..output import Result, UsageError
from ..tracker import dashboard as dashboard_report
from ..tracker import weekly as weekly_report

REPORTS_DIR = "reports"
DASHBOARD_FILE = "dashboard.html"


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "report", "weekly review reports")
    weekly = verbs.add_parser("weekly", help="write the weekly review report")
    weekly.add_argument("--week", help="ISO week such as 2026-W07 (default: this week)")
    weekly.set_defaults(func=cmd_weekly)
    dashboard = verbs.add_parser("dashboard", help="write an offline HTML dashboard of the job search")
    dashboard.add_argument("--out", metavar="PATH",
                           help=f"HTML file to write (default: <workspace>/{REPORTS_DIR}/{DASHBOARD_FILE})")
    dashboard.set_defaults(func=cmd_dashboard)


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


def _dashboard_path(out: str | None) -> Path:
    if not out:
        return paths.workspace_dir() / REPORTS_DIR / DASHBOARD_FILE
    target = Path(out).expanduser()
    if target.is_dir():
        raise UsageError(f"--out must be a file path, not a folder: {target}")
    return target.resolve()


def cmd_dashboard(args) -> Result:
    path = _dashboard_path(args.out)
    conn = db.connect()
    try:
        data = dashboard_report.gather(conn)
    finally:
        conn.close()
    write_text_atomic(path, dashboard_report.render_html(data), newline="\n")
    sections = dashboard_report.section_counts(data)
    audit.log("report.dashboard", str(path), details={"generated": data["generated"], **sections["summary"]})
    return Result(data={"path": str(path), "sections": sections}, text=f"Wrote {path}")
