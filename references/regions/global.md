# Region module: global

The default region. Used by `salary`, `interview`, `upskill-gap` and the apply skills when
`region` is `global`, or when an offer or job is outside India. Norms below are general
patterns, not legal or tax advice. Laws and practice change; check the official source
for the country before relying on a detail. Last reviewed: 2026-12-11.

`offer compare` (without `--region india`) compares offers on gross annual figures:
first-year total, fixed share and variable risk. It does not estimate take-home pay for
other countries. Point the user to the official calculator for their country.

## Contents

1. Currencies and pay conventions by country
2. Notice-period norms
3. Resume vs CV conventions
4. Work authorisation notes
5. Comparing offers across countries

## 1. Currencies and pay conventions

| Country | Currency | How pay is quoted | Watch for |
|---|---|---|---|
| United States | USD | Annual base salary; "total comp" (TC) = base + target bonus + equity (RSUs) per year | 401(k) match, health insurance cost, RSU vesting schedule and cliff, sign-on clawbacks, state income tax differences, at-will employment |
| United Kingdom | GBP | Annual gross salary; take-home after PAYE income tax and National Insurance | Pension contribution (employer and employee), bonus scheme, salary sacrifice, London weighting |
| European Union | EUR (also SEK, DKK, PLN, CZK and others) | Annual gross; some countries quote monthly gross and pay 13 or 14 salaries a year (Germany: annual; Austria, Spain, Portugal, Italy: often 14 payments) | Ask whether the figure is per month or per year and how many payments; social charges vary a lot by country |
| Canada | CAD | Annual salary; hourly for many contract roles | Provincial tax differences, RRSP matching, extended health benefits |
| Australia | AUD | Annual "base + super" or "total package"; superannuation is a compulsory employer contribution on top of or inside the package | Ask "is that inclusive of super?" |
| Singapore | SGD | Monthly salary × 12, plus often a 13th-month "AWS" (annual wage supplement) and variable bonus | CPF contributions apply to citizens and PRs, not to most foreigners on an Employment Pass |
| India | INR | See `references/regions/india.md` (CTC, LPA, in-hand) | |

General rules for every country:

- Ask for **base, bonus target, equity, sign-on, benefits and the pay frequency** separately.
- Equity in private companies is uncertain; never treat it as cash. Ask for the number of
  units, strike price (for options), vesting schedule and the latest valuation, and record
  them as text (`--esops-text`).
- When comparing across currencies, convert at a stated date's rate and say so, and also
  compare cost of living. `offer compare` never converts currencies.

## 2. Notice-period norms

| Country | Typical notice from the employee |
|---|---|
| United States | Two weeks by custom (at-will employment; not usually contractual) |
| United Kingdom | 1 month for most roles; 3 months for senior roles; statutory minimum is 1 week after one month of service |
| Germany, Netherlands, Nordics | 1–3 months, often to the end of a calendar month; senior roles longer |
| France | 1–3 months depending on status (cadre usually 3) |
| Canada | About 2 weeks by custom; provincial rules for employers |
| Australia | 1–4 weeks under the National Employment Standards; contracts often 4 weeks or more |
| Singapore | Set by contract, commonly 1–3 months; payment in lieu is common |
| India | 30, 60 or 90 days; buyout is common (see india.md) |

Garden leave (paid notice away from work) and non-compete clauses vary by country; tell
the user to read their current contract before committing to a start date.

## 3. Resume vs CV conventions

| Market | Document | Length | Conventions |
|---|---|---|---|
| US, Canada | Resume | 1 page (up to about 10 years' experience), 2 pages for senior | No photo, date of birth or marital status (anti-discrimination norms); quantified impact bullets |
| UK, Ireland | CV | 2 pages | No photo; personal statement optional; "references available on request" is outdated |
| Germany, Austria, Switzerland | Lebenslauf (CV) | 1–2 pages, often with a cover letter and certificates (Zeugnisse) | Photo and date of birth still common but optional; tabular, reverse chronological |
| France, Benelux, Nordics | CV | 1–2 pages | Photo optional; languages section expected |
| Australia, New Zealand | Resume (often called CV) | 2–3 pages | No photo; referees often listed late in the process |
| Singapore | Resume | 1–2 pages | Nationality or work-pass status is often stated because it affects hiring |
| Academia (all countries) | Academic CV | No limit | Publications, grants, teaching |

Everywhere: a plain one-column layout parses best in ATS systems, and every claim must
be true (`references/safety.md` rule 6).

## 4. Work authorisation notes

JobPilot does not give immigration advice. Point users to the official government
source and, for anything complex, an immigration lawyer. Useful facts for planning:

- **Say it early and honestly.** Screening questions often ask "Are you authorised to work
  in <country>?" and "Will you now or in the future require sponsorship?" Answer only
  from user-confirmed facts; never guess.
- **United States:** most employer-sponsored work visas (for example H-1B) have annual
  caps and lotteries; some employers do not sponsor at all. Check job posts for "no
  sponsorship".
- **United Kingdom:** the Skilled Worker route needs an employer holding a sponsor
  licence; the government publishes the register of licensed sponsors.
- **European Union:** the EU Blue Card and national skilled-worker permits have salary
  thresholds that differ by country and change yearly.
- **Canada:** Express Entry and employer-driven permits (LMIA) are common routes.
- **Australia:** employer-sponsored skilled visas list eligible occupations.
- **Singapore:** Employment Pass applications are scored on salary and other criteria
  (COMPASS framework).
- **Remote roles** usually still require the right to work in the country where the person
  lives; "remote" rarely means "anywhere".

## 5. Comparing offers across countries

- Compare like for like: gross base, bonus target, guaranteed vs discretionary pay,
  equity (as text), pension or retirement contributions, health cover and paid leave.
- Note the notice period and the earliest realistic start date for each offer.
- Flag relocation costs, visa timelines and the risk of an offer conditional on a visa.
- Use official calculators for take-home pay; label every figure as an estimate.
