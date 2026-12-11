"""`offer add` and `offer compare [--region india]` (package F2, architecture.md 11 and 13)."""

from __future__ import annotations

import math
import re
from typing import Any

from .. import audit, db, paths
from ..cli import group_parser
from ..output import Result, ValidationError
from ..scoring import offer as offer_math

_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
MONEY_FIELDS = ("fixed", "variable", "joining_bonus", "notice_buyout")
REGIONS = ("global", "india")


def register(subparsers) -> None:
    _, verbs = group_parser(subparsers, "offer", "record job offers and compare them")
    add = verbs.add_parser("add", help="record an offer (amounts are annual, in the offer currency)")
    add.add_argument("--application", type=int, help="application id the offer belongs to")
    add.add_argument("--company", help="company name (required without --application)")
    add.add_argument("--fixed", type=float, required=True, help="annual fixed pay")
    add.add_argument("--variable", type=float, default=0.0, help="annual target variable pay")
    add.add_argument("--joining-bonus", type=float, default=0.0, help="one-time joining bonus")
    add.add_argument("--esops-text", help="equity terms as written in the offer")
    add.add_argument("--currency", help="3-letter code (default: config currency)")
    add.add_argument("--location")
    add.add_argument("--notice-buyout", type=float, help="amount the employer pays towards your notice buyout")
    add.add_argument("--notes")
    add.add_argument("--actor", default="user", help="user or skill:<name>")
    add.set_defaults(func=cmd_add)

    comp = verbs.add_parser("compare", help="side-by-side comparison; an estimate, not tax advice")
    comp.add_argument("--region", choices=REGIONS, help="default: config region")
    comp.add_argument("--basic-pct", type=float, default=offer_math.DEFAULT_BASIC_PCT,
                      help="basic as a share of fixed pay (typical 0.4 to 0.5; default 0.5)")
    comp.add_argument("--state", default=offer_math.DEFAULT_STATE,
                      help="Indian state for professional tax (default karnataka)")
    comp.add_argument("--fixed-includes-employer-pf", action="store_true",
                      help="the fixed CTC already contains the employer PF share")
    comp.add_argument("--ids", help="comma-separated offer ids (default: all offers)")
    comp.set_defaults(func=cmd_compare)


# --------------------------------------------------------------------------- add


def _check_amounts(args) -> None:
    if not math.isfinite(args.fixed) or args.fixed <= 0:
        raise ValidationError("--fixed must be a positive annual amount")
    for name in MONEY_FIELDS:
        value = getattr(args, name)
        if value is not None and (not math.isfinite(value) or value < 0):
            raise ValidationError(f"--{name.replace('_', '-')} cannot be negative")


def _currency(raw: str | None) -> str:
    """--currency, else INR for the india region, else the config currency."""
    config = paths.load_config()
    fallback = "INR" if config.get("region") == "india" else config.get("currency") or "USD"
    value = (raw or fallback).strip().upper()
    if not _CURRENCY_RE.match(value):
        source = "--currency" if raw else "config currency"
        raise ValidationError(f"{source} must be a 3-letter ISO code such as INR or USD")
    return value


def _application_company(conn, application_id: int) -> str | None:
    rows = db.query(
        "SELECT a.id, j.company FROM applications a LEFT JOIN jobs j ON j.id = a.job_id WHERE a.id = ?",
        (application_id,),
        conn=conn,
    )
    if not rows:
        raise ValidationError(f"application {application_id} does not exist")
    return rows[0]["company"]


def cmd_add(args) -> Result:
    _check_amounts(args)
    currency = _currency(args.currency)
    if args.application is None and not (args.company or "").strip():
        raise ValidationError("give --application or --company")
    audit.validate_actor(args.actor)
    conn = db.connect()
    try:
        company = (args.company or "").strip() or None
        if args.application is not None:
            job_company = _application_company(conn, args.application)
            company = company or job_company
        values = _offer_values(args, company, currency)
        offer_id = db.insert("offers", values, conn=conn)
        audit.log("offer.add", f"offers/{offer_id}", actor=args.actor,
                  details={"company": company, "currency": currency}, conn=conn)
        conn.commit()
    finally:
        conn.close()
    return Result(data={"id": offer_id, **values},
                  text=f"Recorded offer {offer_id} from {company or 'unknown company'} ({currency}).")


def _offer_values(args, company: str | None, currency: str) -> dict[str, Any]:
    return {
        "application_id": args.application,
        "company": company,
        "fixed": args.fixed,
        "variable": args.variable,
        "joining_bonus": args.joining_bonus,
        "esops_text": args.esops_text,
        "currency": currency,
        "location": args.location,
        "notice_buyout": args.notice_buyout,
        "notes": args.notes,
    }


# --------------------------------------------------------------------------- compare


def _parse_ids(raw: str | None) -> list[int] | None:
    if raw is None:
        return None
    try:
        ids = list(dict.fromkeys(int(part) for part in raw.split(",") if part.strip()))
    except ValueError as exc:
        raise ValidationError("--ids must be comma-separated whole numbers") from exc
    if not ids:
        raise ValidationError("--ids is empty")
    return ids


def _load_offers(ids: list[int] | None) -> list[dict]:
    offers = db.query("SELECT * FROM offers ORDER BY id")
    if ids is None:
        return offers
    found = {offer["id"]: offer for offer in offers}
    missing = [str(i) for i in ids if i not in found]
    if missing:
        raise ValidationError(f"unknown offer id(s): {', '.join(missing)}")
    return [found[i] for i in ids]


def cmd_compare(args) -> Result:
    region = args.region or paths.load_config().get("region") or "global"
    if region not in REGIONS:
        region = "global"
    offers = _load_offers(_parse_ids(args.ids))
    report = offer_math.compare(
        offers,
        region=region,
        basic_pct=args.basic_pct,
        state=args.state,
        fixed_includes_employer_pf=args.fixed_includes_employer_pf,
    )
    return Result(data=report, text=render_compare(report))


def _money(value: Any) -> str:
    return "-" if value is None else f"{value:,.0f}"


def render_compare(report: dict) -> str:
    """Plain-text side-by-side table, one offer per line, best first."""
    if not report["offers"]:
        return "No offers recorded yet. Add one with 'offer add'."
    header = f"{'#':>4}  {'Company':<22} {'Cur':<4} {'Fixed':>12} {'Variable':>11} " \
             f"{'Bonus':>10} {'First year':>12} {'Fixed %':>8} {'Var risk':<8}"
    lines = [f"Offer comparison ({report['label']})", header]
    for row in report["offers"]:
        share = "-" if row["fixed_share"] is None else f"{row['fixed_share'] * 100:.0f}%"
        lines.append(
            f"{row['id']:>4}  {(row['company'] or '-')[:22]:<22} {row['currency'] or '-':<4} "
            f"{_money(row['fixed']):>12} {_money(row['variable']):>11} {_money(row['joining_bonus']):>10} "
            f"{_money(row['first_year_total']):>12} {share:>8} {row['variable_risk']:<8}"
        )
        lines.extend(_in_hand_lines(row.get("in_hand")))
    lines.extend(f"Note: {note}" for note in report["notes"][1:])
    return "\n".join(lines)


def _in_hand_lines(in_hand: dict | None) -> list[str]:
    if not in_hand:
        return []
    tax = in_hand["income_tax"]
    return [
        f"      in-hand ~{_money(in_hand['monthly_in_hand'])}/month "
        f"(gross {_money(in_hand['monthly_gross'])}, PF {_money(in_hand['employee_pf_annual'])}/yr, "
        f"PT {_money(in_hand['professional_tax_annual'])}/yr, tax {_money(tax['total_tax'])}/yr; "
        f"{in_hand['state']}, basic {in_hand['basic_pct']:.0%}) - {in_hand['label']}"
    ]
