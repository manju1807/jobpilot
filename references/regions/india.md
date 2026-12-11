# Region module: India

Used by `salary`, `interview`, `upskill-gap`, the apply skills and `offer compare
--region india`. Figures change every year: check the "last checked" date on each table
and re-verify before relying on a number. Every in-hand figure JobPilot shows is an
**estimate, not tax advice**.

## Contents

1. Pay units: CTC, LPA and in-hand
2. In-hand estimate (what `offer compare --region india` does)
3. Tax slab source table
4. Professional tax by state
5. Notice periods, serving notice and buyout
6. Job boards
7. Resume conventions
8. Hiring seasonality
9. Common offer-letter terms

## 1. Pay units: CTC, LPA and in-hand

- **CTC (cost to company)** is the employer's total yearly cost. It usually bundles:
  - fixed pay (basic, HRA, special allowance, LTA and similar),
  - the employer's PF contribution (12% of basic, sometimes capped at a wage of ₹15,000 a month),
  - gratuity (about 4.81% of basic, paid only after about five years of service),
  - insurance premiums, meal cards and other benefits,
  - target variable pay or performance bonus,
  - sometimes a one-time joining bonus, relocation and ESOPs ("CTC inflation").
- **LPA** means lakhs per annum: 18 LPA = ₹18,00,000 a year. 1 lakh = 1,00,000;
  1 crore = 100 lakh.
- **In-hand** (take-home) is what reaches the bank account each month after employee PF,
  professional tax and TDS (income tax deducted at source).
- Always ask for the **CTC breakup** (annexure) before comparing offers. Two offers with
  the same CTC can differ by more than 10% in monthly in-hand.
- Variable pay is often paid yearly or quarterly, tied to company and individual ratings,
  and may be pro-rated in the first year. Treat it as uncertain until the payout history
  is known.

## 2. In-hand estimate

`python "${CLAUDE_PLUGIN_ROOT}/scripts/jobpilot.py" offer compare --region india` works out,
per INR offer, from the stored annual **fixed** pay:

| Step | Rule | Flag |
|---|---|---|
| Annual gross | fixed pay; minus employer PF if the fixed CTC includes it | `--fixed-includes-employer-pf` |
| Basic | `basic_pct × fixed` (default 0.5; typical 0.4–0.5) | `--basic-pct` |
| Employee PF | 12% of basic | |
| Professional tax | state table in section 4 (default Karnataka) | `--state` |
| Income tax | new regime, tax year 2026-27: standard deduction, slabs, 87A rebate with marginal relief, surcharge with marginal relief, 4% cess | |
| In-hand | gross − employee PF − professional tax − income tax; monthly = annual / 12 | |

Simplifications (tell the user):

- Variable pay and joining bonus are excluded from the monthly figure. They are taxed in
  the year they are paid, usually at the marginal rate.
- PF is on full basic. Many employers cap PF at 12% of ₹15,000 (₹1,800 a month); ask HR.
- Professional tax uses the state's top slab, or 0 below that slab's threshold.
- No other income, no employer NPS (80CCD(2)) and no other deductions are modelled.
- Residents only. The 87A rebate is not available to non-residents.
- The old regime is not modelled. Under the old regime, deductions (80C, HRA, home loan)
  can change the answer; suggest a CA or the official calculator for that comparison.

## 3. Tax slab source table

Last checked: 2026-12-11.

| Item | Value used | Source |
|---|---|---|
| Regime | New regime, the default for individuals (section 115BAC of the 1961 Act; carried into the Income-tax Act, 2025) | incometax.gov.in, "Salaried Individuals for AY 2026-27": https://www.incometax.gov.in/iec/foportal/help/individual/return-applicable-1 |
| Slabs | 0–4L nil; 4–8L 5%; 8–12L 10%; 12–16L 15%; 16–20L 20%; 20–24L 25%; above 24L 30% | same page (AY 2026-27); set by the Finance Act, 2025 |
| Standard deduction (salary) | ₹75,000 or the salary, whichever is lower | Income Tax Department, "Employees – Benefits allowable": https://www.incometaxindia.gov.in/w/individual-and-huf-benefits-allowable ; CBDT ITR-1 validation rules AY 2026-27 |
| Section 87A rebate | up to ₹60,000 when taxable income ≤ ₹12,00,000; marginal relief just above | incometax.gov.in page above; PIB, "No income tax on annual income up to Rs. 12 lakh under new tax regime" (Budget 2025-26): https://www.pib.gov.in/PressReleasePage.aspx?PRID=2098406 |
| Surcharge | 10% above ₹50L, 15% above ₹1Cr, 25% above ₹2Cr (new-regime cap), with marginal relief | incometax.gov.in page above |
| Health and education cess | 4% of tax plus surcharge | incometax.gov.in page above |
| Tax year 2026-27 | Income-tax Act, 2025 in force from 1 April 2026; Budget 2026-27 announced no change to personal slabs, rebate or standard deduction | PIB, "Summary of Union Budget 2026-27" (1 Feb 2026): https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/feb/doc202621776101.pdf |

**Verification flag.** The slab table on incometax.gov.in is published for AY 2026-27
(income earned in FY 2025-26). For tax year 2026-27 (FY 2026-27), JobPilot relies on the
Budget 2026-27 summary, which changes no personal slabs. A separately published official
slab table for tax year 2026-27 under the Income-tax Act, 2025 was not found when last
checked. Re-check after each Union Budget and update `scripts/jobpilot/scoring/offer.py`
and this table together.

## 4. Professional tax by state

Professional tax is a state levy, capped at ₹2,500 a year by Article 276 of the
Constitution. The CLI uses the annual amount at each state's top slab, and 0 below that
slab's monthly threshold. Last checked: 2026-12-11. Verify against the state notification.

| State (`--state`) | Annual at top slab | Top slab starts at (monthly gross) | Note |
|---|---|---|---|
| `karnataka` (default) | ₹2,500 | ₹25,000 | ₹200 a month, ₹300 in February: Karnataka Tax on Professions, Trades, Callings and Employments (Amendment) Act, 2025 (Act 33 of 2025), from 1 Apr 2025. Earlier rule: ₹200 × 12 = ₹2,400 |
| `maharashtra` | ₹2,500 | ₹10,000 (men); ₹25,000 (women) | ₹200 a month, ₹300 in February |
| `tamil-nadu` | ₹2,500 | ~₹12,500 (half-yearly slab) | Collected half-yearly by local bodies; amount varies by corporation |
| `kerala` | ₹2,500 | ~₹20,834 (half-yearly slab) | Half-yearly, by local bodies |
| `telangana` | ₹2,400 | ₹20,000 | ₹200 a month |
| `andhra-pradesh` | ₹2,400 | ₹20,000 | ₹200 a month |
| `west-bengal` | ₹2,400 | ₹40,000 | ₹200 a month |
| `gujarat` | ₹2,400 | ₹12,000 | ₹200 a month |
| `delhi`, `haryana`, `uttar-pradesh`, `rajasthan` | ₹0 | – | No professional tax on salaries |

Under the new regime, professional tax is not deductible from taxable income.

## 5. Notice periods, serving notice and buyout

- **Norms.** 30 days is common at startups and for juniors; 60 days at many mid-size firms;
  90 days at large IT services firms, banks and many MNCs. Some contracts require notice
  during probation too, usually shorter.
- **Serving notice.** Candidates often job-hunt while serving notice. Recruiters ask
  "Are you serving notice? What is your last working day (LWD)?" Immediate joiners and
  people already serving notice get priority for urgent roles.
- **Early release.** The current employer may release early at its discretion, typically
  after handover. Ask in writing and keep the reply.
- **Buyout.** The candidate pays the current employer for the unserved days, usually
  basic (or sometimes gross) pay for those days, recovered from the final settlement.
  Some new employers reimburse the buyout, as a joining bonus or a separate payment,
  often with a clawback if the person leaves within 12 months. `offer add
  --notice-buyout` records the amount the new employer agreed to pay towards it.
- **Considerations to raise with the user (not legal advice):**
  - Get the buyout policy from HR in writing: which components count, and whether
    unused leave can be adjusted against the notice.
  - Compare the buyout cost with the offer's joining bonus and any clawback terms.
  - A reimbursed buyout is usually taxable as salary in the year it is paid.
  - Do not stop working without a written release; "absconding" can affect relieving
    letters and background verification.
  - Leaving early can forfeit unvested ESOPs, bonuses or retention payments. Check the
    current offer letter and ESOP grant.
  - Holding several offers and backing out late is common but can damage relationships;
    be honest with recruiters about the timeline.

## 6. Job boards

| Board | Typical use |
|---|---|
| Naukri | Largest Indian board; recruiters search profiles, so profile freshness and keywords matter. Daily caps apply in JobPilot (`references/boards/naukri.md`) |
| LinkedIn | Professional network plus Easy Apply; strongest for MNCs and referrals |
| Instahyre | Curated tech roles; companies reach out to candidates |
| Cutshort | Tech roles with skill matching, many startups |
| Wellfound (formerly AngelList Talent) | Startups, often with salary and equity ranges listed |
| foundit (formerly Monster India) | General board, strong in services and non-tech roles |
| Hirist | Tech and IT roles, mid to senior |
| Company career pages and ATS (Greenhouse, Lever, Ashby, Workday) | Direct applications; often faster responses than boards |

## 7. Resume conventions

- Length: 1 page under about 5 years of experience, 2 pages above. Reverse chronological.
- Commonly included in India, unlike the US or UK: total experience, current CTC,
  expected CTC, notice period and current location in a header or summary line (also
  asked as screening questions). Add them only if the user wants to share them.
- Leave out date of birth, marital status, religion, photo and father's name unless an
  employer specifically asks. Many older templates include them, but they are not needed.
- Use INR with LPA ("18 LPA") or the full figure. Avoid mixing lakh and million formats.
- A "Skills" block near the top helps Naukri keyword search. Quantified impact bullets
  still matter more for humans.
- Mention certifications and degree with university and year, and a CGPA or percentage
  only if strong.

## 8. Hiring seasonality

- **January to March:** budgets reset for the April–March financial year; strong hiring
  from mid-January.
- **April to June:** appraisal cycles finish, so many people resign after the bonus or
  hike; replacement hiring rises.
- **July to September:** steady hiring; campus hiring planning.
- **October to November:** Diwali festive period slows interviews; offers may be timed
  around bonuses.
- **December:** year-end holidays slow decisions at MNCs; startups keep hiring.
- Campus hiring runs from about August to December for final-year students.
- Big holidays (Diwali, Holi, Eid, Christmas, Pongal or Onam regionally) delay responses.
  Avoid scheduling follow-ups in those weeks.

## 9. Common offer-letter terms

| Term | Meaning |
|---|---|
| Fixed pay | Basic + HRA + allowances; paid monthly |
| Variable / PLI | Performance-linked incentive; ask for the payout history |
| Joining bonus | One-time; often clawed back if you leave within 12 months |
| Retention bonus | Paid after a set tenure |
| ESOPs | Options with vesting (often 4 years with a 1-year cliff); get the strike price, vesting, exercise window and the company's last valuation in writing |
| Gratuity | Paid after about 5 years; part of CTC but not monthly pay |
| Relocation | One-time; may be reimbursement-based |
| Background verification (BGV) | Checks past employment and education; relieving letters matter |
