"""India in-hand estimate (scoring/offer.py): income tax, PF and professional tax.

Every expected figure is worked out by hand in the comments, using the new-regime
rules for tax year 2026-27 listed in references/regions/india.md:
standard deduction 75,000; slabs 0-4L nil, 4-8L 5%, 8-12L 10%, 12-16L 15%,
16-20L 20%, 20-24L 25%, above 24L 30%; 87A rebate up to 60,000 when taxable
income <= 12L (with marginal relief); surcharge 10% above 50L; cess 4%.
"""

from __future__ import annotations

import pytest

from jobpilot.output import ValidationError
from jobpilot.scoring import offer as om


@pytest.mark.parametrize(
    "taxable, expected",
    [
        (0, 0),
        (400_000, 0),
        # 4L-8L at 5% = 20,000
        (800_000, 20_000),
        # 20,000 + 4L at 10% = 60,000
        (1_200_000, 60_000),
        # 60,000 + 60,000 (12-16L) + 80,000 (16-20L) + 1,00,000 (20-24L) = 3,00,000
        (2_400_000, 300_000),
        # 3,00,000 + 30% of 6,00,000 = 4,80,000
        (3_000_000, 480_000),
    ],
)
def test_slab_tax_band_edges(taxable, expected):
    assert om.slab_tax(taxable) == pytest.approx(expected)


def test_zero_tax_up_to_12_75_lakh_salary():
    # 12,75,000 - 75,000 = 12,00,000 taxable; slab tax 60,000; rebate 60,000 -> 0.
    tax = om.income_tax(1_275_000)
    assert tax["taxable_income"] == 1_200_000
    assert tax["slab_tax"] == 60_000
    assert tax["rebate_87a"] == 60_000
    assert tax["total_tax"] == 0


def test_rebate_marginal_relief_just_above_12_lakh():
    # 12,85,000 - 75,000 = 12,10,000 taxable.
    # Slab tax: 60,000 + 15% of 10,000 = 61,500.
    # Marginal relief: tax cannot exceed income above 12L = 10,000, so rebate = 51,500.
    # Cess 4% of 10,000 = 400. Total 10,400.
    tax = om.income_tax(1_285_000)
    assert tax["slab_tax"] == 61_500
    assert tax["rebate_87a"] == 51_500
    assert tax["cess"] == 400
    assert tax["total_tax"] == 10_400


def test_tax_on_18_lakh_salary():
    # 18,00,000 - 75,000 = 17,25,000 taxable.
    # 20,000 + 40,000 + 60,000 (12-16L) + 20% of 1,25,000 = 25,000 -> 1,45,000.
    # No rebate (above 12L by far). Cess 5,800. Total 1,50,800.
    tax = om.income_tax(1_800_000)
    assert tax["slab_tax"] == 145_000
    assert tax["rebate_87a"] == 0
    assert tax["total_tax"] == 150_800


def test_tax_on_30_lakh_salary():
    # 30,00,000 - 75,000 = 29,25,000 taxable.
    # 3,00,000 + 30% of 5,25,000 = 1,57,500 -> 4,57,500. Cess 18,300. Total 4,75,800.
    assert om.income_tax(3_000_000)["total_tax"] == 475_800


def test_surcharge_ten_percent_above_50_lakh():
    # 60,75,000 - 75,000 = 60,00,000 taxable.
    # Slab tax: 3,00,000 + 30% of 36,00,000 = 13,80,000. Surcharge 10% = 1,38,000.
    # Relief cap: tax at 50L (10,80,000) + 10,00,000 income above 50L = 20,80,000 > 15,18,000.
    # Cess 4% of 15,18,000 = 60,720. Total 15,78,720.
    tax = om.income_tax(6_075_000)
    assert tax["surcharge"] == 138_000
    assert tax["total_tax"] == 1_578_720


def test_surcharge_marginal_relief_just_above_50_lakh():
    # 50,85,000 - 75,000 = 50,10,000 taxable.
    # Slab tax: 3,00,000 + 30% of 26,10,000 = 10,83,000. Full surcharge 1,08,300.
    # Cap: 10,80,000 (tax at 50L) + 10,000 = 10,90,000, so surcharge = 7,000.
    # Cess 4% of 10,90,000 = 43,600. Total 11,33,600.
    tax = om.income_tax(5_085_000)
    assert tax["surcharge"] == 7_000
    assert tax["total_tax"] == 1_133_600


def test_income_below_standard_deduction_is_untaxed():
    tax = om.income_tax(50_000)
    assert tax["taxable_income"] == 0 and tax["total_tax"] == 0


def test_negative_income_rejected():
    with pytest.raises(ValidationError):
        om.income_tax(-1)


# --------------------------------------------------------------------------- PF


@pytest.mark.parametrize(
    "fixed, basic_pct, expected",
    [
        # basic = 50% of 24,00,000 = 12,00,000; 12% = 1,44,000
        (2_400_000, 0.5, 144_000),
        # basic = 40% of 24,00,000 = 9,60,000; 12% = 1,15,200
        (2_400_000, 0.4, 115_200),
        # basic = 45% of 10,00,000 = 4,50,000; 12% = 54,000
        (1_000_000, 0.45, 54_000),
    ],
)
def test_employee_pf_is_12_percent_of_basic(fixed, basic_pct, expected):
    assert om.employee_pf(fixed, basic_pct) == pytest.approx(expected)


@pytest.mark.parametrize("basic_pct", [0.0, 0.05, 1.5])
def test_basic_pct_out_of_range(basic_pct):
    with pytest.raises(ValidationError):
        om.employee_pf(1_000_000, basic_pct)


# --------------------------------------------------------------------------- PT


def test_professional_tax_default_is_karnataka():
    # Karnataka Act 33 of 2025: 200/month, 300 in February = 2,500 a year at >= 25,000/month.
    assert om.professional_tax(None, 100_000) == 2_500
    assert om.professional_tax("Karnataka", 25_000) == 2_500
    assert om.professional_tax("karnataka", 24_999) == 0


@pytest.mark.parametrize(
    "state, expected",
    [("maharashtra", 2_500), ("west bengal", 2_400), ("Tamil_Nadu", 2_500), ("delhi", 0)],
)
def test_professional_tax_state_table(state, expected):
    assert om.professional_tax(state, 200_000) == expected


def test_unknown_state_rejected():
    with pytest.raises(ValidationError, match="unknown state"):
        om.professional_tax("atlantis", 100_000)


# --------------------------------------------------------------------------- in-hand


def test_in_hand_estimate_24_lakh_karnataka():
    # Fixed 24,00,000, basic 50% -> PF 1,44,000. PT 2,500.
    # Tax: taxable 23,25,000 -> 2,00,000 + 25% of 3,25,000 = 2,81,250; cess 11,250 -> 2,92,500.
    # Annual in-hand = 24,00,000 - 1,44,000 - 2,500 - 2,92,500 = 19,61,000.
    # Monthly = 19,61,000 / 12 = 1,63,416.67 -> 1,63,417.
    est = om.in_hand_estimate(2_400_000)
    assert est["label"] == "estimate, not tax advice"
    assert est["monthly_gross"] == 200_000
    assert est["employee_pf_annual"] == 144_000
    assert est["professional_tax_annual"] == 2_500
    assert est["income_tax"]["total_tax"] == 292_500
    assert est["annual_in_hand"] == 1_961_000
    assert est["monthly_in_hand"] == 163_417


def test_in_hand_parameters_change_the_result():
    # basic 40% -> PF 1,15,200 (saves 28,800 vs 50%); Delhi -> no PT (saves 2,500).
    # Annual in-hand = 24,00,000 - 1,15,200 - 0 - 2,92,500 = 19,92,300.
    est = om.in_hand_estimate(2_400_000, basic_pct=0.4, state="delhi")
    assert est["employee_pf_annual"] == 115_200
    assert est["professional_tax_annual"] == 0
    assert est["annual_in_hand"] == 1_992_300


def test_fixed_including_employer_pf_lowers_gross():
    # Fixed CTC 24,00,000 includes employer PF 1,44,000 -> gross 22,56,000.
    # Taxable 21,81,000 -> 2,00,000 + 25% of 1,81,000 = 2,45,250; cess 9,810 -> 2,55,060.
    # In-hand = 22,56,000 - 1,44,000 - 2,500 - 2,55,060 = 18,54,440.
    est = om.in_hand_estimate(2_400_000, fixed_includes_employer_pf=True)
    assert est["annual_gross"] == 2_256_000
    assert est["income_tax"]["total_tax"] == 255_060
    assert est["annual_in_hand"] == 1_854_440


def test_in_hand_needs_positive_fixed():
    with pytest.raises(ValidationError):
        om.in_hand_estimate(0)


# --------------------------------------------------------------------------- compare


def _offer(offer_id, fixed, variable=0, bonus=0, currency="INR", company=None):
    return {"id": offer_id, "company": company or f"Example Co {offer_id}", "fixed": fixed,
            "variable": variable, "joining_bonus": bonus, "currency": currency}


def test_compare_orders_by_first_year_total_then_fixed():
    offers = [
        _offer(1, 1_800_000, 200_000),            # first year 20,00,000
        _offer(2, 2_000_000, 0, 100_000),         # first year 21,00,000
        _offer(3, 1_600_000, 400_000),            # first year 20,00,000, lower fixed than #1
    ]
    report = om.compare(offers)
    assert [row["id"] for row in report["offers"]] == [2, 1, 3]
    assert report["label"] == "estimate, not tax advice"


def test_compare_groups_currencies_and_warns():
    offers = [_offer(1, 150_000, currency="USD"), _offer(2, 2_000_000, currency="INR")]
    report = om.compare(offers, region="india")
    assert [row["currency"] for row in report["offers"]] == ["INR", "USD"]
    assert any("not converted" in note for note in report["notes"])
    assert report["offers"][0]["in_hand"]["monthly_in_hand"] > 0
    assert report["offers"][1]["in_hand"] is None


@pytest.mark.parametrize(
    "fixed, variable, risk",
    [(1_000_000, 0, "low"), (900_000, 100_000, "medium"), (800_000, 200_000, "high")],
)
def test_variable_risk_bands(fixed, variable, risk):
    # 0% -> low; 10% -> medium (low is < 10%); 20% -> high (medium is < 20%).
    assert om.variable_risk(fixed, variable) == risk


def test_fixed_share():
    row = om.offer_summary(_offer(1, 1_500_000, 500_000))
    assert row["fixed_share"] == 0.75 and row["first_year_total"] == 2_000_000
