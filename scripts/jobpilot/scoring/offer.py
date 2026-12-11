"""Offer comparison and the India CTC-to-in-hand estimate (architecture.md section 13).

Everything here is an estimate, not tax advice. The figures and their sources are
listed in references/regions/india.md ("Tax slab source table"); keep the two in sync.

India model, per year:

* gross salary   = fixed (optionally minus employer PF when the fixed CTC includes it)
* employee PF    = 12% of basic, basic = ``basic_pct`` x fixed
* professional   = state table below (annual amount at the top slab)
* income tax     = new regime for tax year 2026-27: standard deduction, slabs,
                   section 87A rebate with marginal relief, surcharge, 4% cess
* in-hand        = gross - employee PF - professional tax - income tax
"""

from __future__ import annotations

import math
from typing import Any, Iterable

from ..output import ValidationError

DISCLAIMER = "estimate, not tax advice"

TAX_YEAR = "2026-27"
TAX_YEAR_NOTE = (
    "Tax year 2026-27 (1 Apr 2026 - 31 Mar 2027, Income-tax Act 2025). Slabs, rebate and "
    "standard deduction as published for AY 2026-27 and left unchanged by Budget 2026-27."
)

# New-regime slabs: (upper bound of the band, rate). None = no upper bound.
NEW_REGIME_SLABS: tuple[tuple[float | None, float], ...] = (
    (400_000, 0.00),
    (800_000, 0.05),
    (1_200_000, 0.10),
    (1_600_000, 0.15),
    (2_000_000, 0.20),
    (2_400_000, 0.25),
    (None, 0.30),
)
STANDARD_DEDUCTION = 75_000
REBATE_87A_MAX = 60_000
REBATE_87A_INCOME_LIMIT = 1_200_000
CESS_RATE = 0.04
# Surcharge bands for the new regime: (income above, rate). Capped at 25%.
SURCHARGE_BANDS: tuple[tuple[float, float], ...] = (
    (20_000_000, 0.25),
    (10_000_000, 0.15),
    (5_000_000, 0.10),
)

EMPLOYEE_PF_RATE = 0.12
PF_WAGE_CEILING_MONTHLY = 15_000
PF_CEILING_NOTE = (
    "Employee PF is estimated at 12% of the full basic pay. The statutory PF wage ceiling is "
    f"INR {PF_WAGE_CEILING_MONTHLY:,} a month: many employers cap PF at 12% of that "
    f"(INR {round(PF_WAGE_CEILING_MONTHLY * EMPLOYEE_PF_RATE):,} a month), which raises in-hand pay. "
    "Check the offer letter's PF line."
)
DEFAULT_BASIC_PCT = 0.5
MIN_BASIC_PCT, MAX_BASIC_PCT = 0.1, 1.0
MONTHS = 12

DEFAULT_STATE = "karnataka"
# Annual professional tax at the top slab and the monthly gross where that slab starts.
# Below the threshold the estimate uses 0 (lower slabs are simplified away).
PROFESSIONAL_TAX: dict[str, dict[str, float]] = {
    "karnataka": {"annual": 2_500, "monthly_threshold": 25_000},
    "maharashtra": {"annual": 2_500, "monthly_threshold": 10_000},
    "tamil-nadu": {"annual": 2_500, "monthly_threshold": 12_500},
    "kerala": {"annual": 2_500, "monthly_threshold": 20_834},
    "telangana": {"annual": 2_400, "monthly_threshold": 20_000},
    "andhra-pradesh": {"annual": 2_400, "monthly_threshold": 20_000},
    "west-bengal": {"annual": 2_400, "monthly_threshold": 40_000},
    "gujarat": {"annual": 2_400, "monthly_threshold": 12_000},
    "delhi": {"annual": 0, "monthly_threshold": 0},
    "haryana": {"annual": 0, "monthly_threshold": 0},
    "uttar-pradesh": {"annual": 0, "monthly_threshold": 0},
    "rajasthan": {"annual": 0, "monthly_threshold": 0},
}

VARIABLE_RISK_BANDS = ((0.10, "low"), (0.20, "medium"))


# --------------------------------------------------------------------------- income tax


def slab_tax(taxable: float) -> float:
    """Tax on ``taxable`` income from the new-regime slabs (before rebate and cess)."""
    tax, lower = 0.0, 0.0
    for upper, rate in NEW_REGIME_SLABS:
        top = taxable if upper is None else min(taxable, upper)
        if top > lower:
            tax += (top - lower) * rate
        if upper is None or taxable <= upper:
            break
        lower = upper
    return tax


def rebate_87a(taxable: float, tax: float) -> float:
    """Section 87A rebate, including marginal relief just above the income limit."""
    if taxable <= REBATE_87A_INCOME_LIMIT:
        return min(tax, REBATE_87A_MAX)
    excess = taxable - REBATE_87A_INCOME_LIMIT
    return max(0.0, tax - excess)


def surcharge(taxable: float, tax: float) -> float:
    """Surcharge with marginal relief at each band threshold."""
    for threshold, rate in SURCHARGE_BANDS:
        if taxable > threshold:
            full = tax * rate
            tax_at_threshold = slab_tax(threshold) * (1 + _rate_below(threshold))
            relief_cap = tax_at_threshold + (taxable - threshold) - tax
            return max(0.0, min(full, relief_cap))
    return 0.0


def _rate_below(threshold: float) -> float:
    for lower_threshold, rate in SURCHARGE_BANDS:
        if threshold > lower_threshold:
            return rate
    return 0.0


def income_tax(gross_salary: float) -> dict[str, Any]:
    """New-regime income tax on annual salary income, with each step shown."""
    if gross_salary < 0:
        raise ValidationError("gross salary cannot be negative")
    taxable = max(0.0, gross_salary - STANDARD_DEDUCTION)
    base = slab_tax(taxable)
    rebate = rebate_87a(taxable, base)
    after_rebate = base - rebate
    extra = surcharge(taxable, after_rebate)
    cess = (after_rebate + extra) * CESS_RATE
    return {
        "gross_salary": round(gross_salary),
        "standard_deduction": round(min(gross_salary, STANDARD_DEDUCTION)),
        "taxable_income": round(taxable),
        "slab_tax": round(base),
        "rebate_87a": round(rebate),
        "surcharge": round(extra),
        "cess": round(cess),
        "total_tax": round(after_rebate + extra + cess),
    }


# --------------------------------------------------------------------------- PF and PT


def check_basic_pct(basic_pct: float) -> float:
    if not math.isfinite(basic_pct) or not MIN_BASIC_PCT <= basic_pct <= MAX_BASIC_PCT:
        raise ValidationError(
            f"--basic-pct must be between {MIN_BASIC_PCT} and {MAX_BASIC_PCT} (typical: 0.4 to 0.5)"
        )
    return basic_pct


def employee_pf(fixed: float, basic_pct: float = DEFAULT_BASIC_PCT) -> float:
    """Annual employee PF: 12% of basic, where basic = basic_pct x fixed."""
    check_basic_pct(basic_pct)
    return fixed * basic_pct * EMPLOYEE_PF_RATE


def normalise_state(state: str | None) -> str:
    key = (state or DEFAULT_STATE).strip().lower().replace(" ", "-").replace("_", "-")
    if key not in PROFESSIONAL_TAX:
        known = ", ".join(sorted(PROFESSIONAL_TAX))
        raise ValidationError(f"unknown state {state!r} for professional tax: use one of {known}")
    return key


def professional_tax(state: str | None, monthly_gross: float) -> float:
    """Annual professional tax for the state's top slab (0 below its threshold)."""
    rule = PROFESSIONAL_TAX[normalise_state(state)]
    return float(rule["annual"]) if monthly_gross >= rule["monthly_threshold"] else 0.0


# --------------------------------------------------------------------------- in-hand


def in_hand_estimate(
    fixed: float,
    *,
    basic_pct: float = DEFAULT_BASIC_PCT,
    state: str | None = DEFAULT_STATE,
    fixed_includes_employer_pf: bool = False,
) -> dict[str, Any]:
    """Monthly and annual in-hand pay from annual fixed pay (variable and bonus excluded)."""
    if fixed is None or not math.isfinite(fixed) or fixed <= 0:
        raise ValidationError("fixed pay must be a positive amount")
    pf = employee_pf(fixed, basic_pct)
    gross = fixed - pf if fixed_includes_employer_pf else fixed
    tax = income_tax(gross)
    pt = professional_tax(state, gross / MONTHS)
    annual = gross - pf - pt - tax["total_tax"]
    return {
        "label": DISCLAIMER,
        "tax_year": TAX_YEAR,
        "state": normalise_state(state),
        "basic_pct": basic_pct,
        "annual_gross": round(gross),
        "monthly_gross": round(gross / MONTHS),
        "employee_pf_annual": round(pf),
        "professional_tax_annual": round(pt),
        "income_tax": tax,
        "annual_in_hand": round(annual),
        "monthly_in_hand": round(annual / MONTHS),
    }


# --------------------------------------------------------------------------- compare


def variable_risk(fixed: float, variable: float) -> str:
    share = variable / (fixed + variable) if fixed + variable > 0 else 0.0
    for limit, label in VARIABLE_RISK_BANDS:
        if share < limit:
            return label
    return "high"


def offer_summary(offer: dict[str, Any]) -> dict[str, Any]:
    """First-year total, fixed share and variable risk for one stored offer."""
    fixed = float(offer.get("fixed") or 0)
    variable = float(offer.get("variable") or 0)
    bonus = float(offer.get("joining_bonus") or 0)
    annual_ctc = fixed + variable
    return {
        "id": offer.get("id"),
        "company": offer.get("company"),
        "currency": offer.get("currency"),
        "location": offer.get("location"),
        "fixed": round(fixed),
        "variable": round(variable),
        "joining_bonus": round(bonus),
        "first_year_total": round(annual_ctc + bonus),
        "fixed_share": round(fixed / annual_ctc, 3) if annual_ctc else None,
        "variable_risk": variable_risk(fixed, variable),
        "notice_buyout": offer.get("notice_buyout"),
        "esops_text": offer.get("esops_text"),
    }


def _sort_key(row: dict[str, Any]) -> tuple:
    return (row["currency"] or "", -row["first_year_total"], -row["fixed"], row["id"] or 0)


def compare(
    offers: Iterable[dict[str, Any]],
    *,
    region: str = "global",
    basic_pct: float = DEFAULT_BASIC_PCT,
    state: str | None = DEFAULT_STATE,
    fixed_includes_employer_pf: bool = False,
) -> dict[str, Any]:
    """Side-by-side comparison, best first-year total first within each currency."""
    rows = [offer_summary(offer) for offer in offers]
    if region == "india":
        check_basic_pct(basic_pct)
        normalise_state(state)
        for row in rows:
            row["in_hand"] = _india_in_hand(row, basic_pct, state, fixed_includes_employer_pf)
    rows.sort(key=_sort_key)
    currencies = sorted({row["currency"] or "?" for row in rows})
    notes = [DISCLAIMER]
    if len(currencies) > 1:
        notes.append("offers use different currencies and are not converted; rank within a currency only")
    if region == "india":
        notes += [TAX_YEAR_NOTE, PF_CEILING_NOTE]
    return {"label": DISCLAIMER, "region": region, "offers": rows, "notes": notes}


def _india_in_hand(
    row: dict, basic_pct: float, state: str | None, includes_pf: bool
) -> dict[str, Any] | None:
    if (row["currency"] or "INR").upper() != "INR":
        return None
    if row["fixed"] <= 0:
        return None
    return in_hand_estimate(
        row["fixed"], basic_pct=basic_pct, state=state, fixed_includes_employer_pf=includes_pf
    )
