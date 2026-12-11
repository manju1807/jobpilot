# Resume rubric: 100 points for tech roles

Used by `/jobpilot:resume-review`, `/jobpilot:tailor` and the `resume-specialist` agent.
The deterministic part runs in `scripts/jobpilot/scoring/resume.py`
(`resume score`); the check IDs below are the IDs in its output. The model judges
only the three checks marked **judged** and passes them back with `--judgments`.

The weights are a design choice, not a validated model. Apply the rules; do not quote
interview-rate statistics as facts.

## Non-negotiable: never fabricate

- Never invent or inflate a metric, date, employer, title, degree or skill.
- Where a bullet needs a number the resume does not have, suggest a **slot** and ask:
  `Cut checkout load time by [X%] by ...`. The user fills it with a real value or drops it.
- Suggest "built / shipped / launched" freely. Suggest "led / managed / owned" only after
  the user confirms it is true.
- Facts with provenance `ai_inferred` never appear in a resume.

## Parse gate (caps the total at 40)

The gate fails when the file is image-only, fewer than 300 characters of text are
extracted, or the email/phone appear only in a page header or footer (detected for
DOCX). Fix the gate before anything else; it is always the first "top fix".

## Categories and checks

| ID | Category (points) | Check | Pts | Pass rule |
|---|---|---|---|---|
| A1 | ATS parseability (15) | Text is extractable | 5 | >= 300 chars of selectable text |
| A2 | | Email and phone in the body | 3 | Both found in body text |
| A3 | | Conventional headings | 3 | Experience, Education, Skills (freshers: Projects may replace Experience) |
| A4 | | Clean text round-trip | 2 | < 2% garbled characters |
| A5 | | Single column, no tables/images/skill bars | 2 | None detected |
| B1 | Structure and length (10) | Length fits seniority | 4 | Fresher and 2-5 yrs: 400-750 words, 1 page. Senior: 450-1,100 words, <= 2 pages. Within 20% gives half |
| B2 | | Dated, reverse-chronological roles | 3 | Every role dated; newest first; one date format |
| B3 | | Experience before Education | 2 | Freshers may lead with Education |
| B4 | | No personal details | 1 | No DOB, marital status, father's name, "Declaration" |
| C1 | Contact and links (5) | Name, email, phone, city | 2 | 0.5 each |
| C2 | | LinkedIn plus GitHub or portfolio | 2 | 1 each |
| C3 | | Personal email | 1 | Not the current employer's domain |
| D1 | Impact bullets (25) | Quantified bullets | 8 | >= 50% of Experience/Projects bullets carry a number (freshers >= 30%) |
| D2 | | Action-verb starts | 5 | >= 80% verb-first; no "Responsible for / Worked on / Helped" |
| D3 | | **Impact quality (judged)** | 5 | See judging guide |
| D4 | | Concise bullets | 4 | Each 6-32 words (about two lines); 3-5 bullets for each of the two most recent roles |
| D5 | | No personal pronouns | 3 | No I, me, my, we, our, you |
| E1 | Skills (10) | Compact grouped block | 4 | Skills section exists; <= 8 rows, <= 40 items |
| E2 | | Skills evidenced | 4 | >= 60% of listed hard skills appear in Experience or Projects |
| E3 | | No filler or self-ratings | 2 | No office basics, soft-skill claims, stars, % or "Expert" |
| F1 | JD match (20) | Weighted term coverage | 20 | `scoring/jdmatch.py`; only with `--jd`, otherwise the total is out of 80, rescaled to 100 |
| G1 | Projects, education, extras (10) | Projects | 5 | Freshers: >= 2 with stack, link and outcome. 2-5 yrs: optional (3/5 without). Senior: optional (5/5 without) |
| G2 | | Education formatted | 3 | Degree, institution, year |
| G3 | | Certifications, awards, coding profiles | 2 | Any relevant one present |
| H1 | Language and polish (5) | **Spelling, placeholders, duplicates (judged)** | 3 | See judging guide |
| H2 | | **Buzzwords, adverbs, generic AI wording (judged)** | 2 | See judging guide |

JD match: target 65-80% coverage with in-context evidence. High coverage that comes mostly
from the skills list is a stuffing warning, not a win.

## Judging guide (D3, H1, H2)

Read the resume text from `resume score --json` (or `resume ats-preview`). Score each
check, then re-run `resume score <id|path> --judgments '<json>'`:

```json
{"D3": {"score": 3, "note": "2 of 5 recent bullets state an outcome", "fix": "Rewrite bullet 2 as ..."},
 "H1": {"score": 3, "note": "no errors found"},
 "H2": {"score": 1, "note": "'leveraged synergies' and 'successfully' in role 1"}}
```

Aliases: `impact_quality` = D3, `language_polish` = H1, `language_wording` = H2.

**D3 Impact quality (0-5).** Do the bullets follow "accomplished X, measured by Y, by
doing Z"? XYZ is a checklist, not a strict word order.

| Score | Anchor |
|---|---|
| 5 | >= 70% of bullets show a result, a measure and the method; the first 5-8 words hook |
| 4 | About half are complete; the rest name a result without a method or measure |
| 3 | Results named but rarely measured; some duties-style bullets |
| 1-2 | Mostly duties ("handled", "maintained") with little outcome |
| 0 | No achievement bullets |

Seniors also need scope signals: team size, systems owned, architecture decisions,
mentoring. AI-assisted work counts only when the JD or role asks for it, and must be shown
as a concrete outcome, not a tool name.

**H1 Spelling, placeholders, duplicates (0-3).** 3 = no errors; subtract 1 per spelling or
grammar error, leftover placeholder (`XXX`, `TODO`, `TBD`, `[company]`, `Lorem`, `NaN`) or
repeated bullet. Tense: past for past roles, present for the current role.

**H2 Wording (0-2).** 2 = specific and plain; 1 = one or two clichés or adverbs
("results-driven", "team player", "successfully", "seamlessly"); 0 = generic, AI-sounding
text that could describe anyone. Every flagged phrase needs a concrete replacement.

## Resolved conflicts between guidance sources

| Topic | Rule |
|---|---|
| Pronouns | None on the resume. First person is fine in the Naukri profile summary and LinkedIn About. |
| Bullets per role | 3-5 for recent roles, 1-3 for older roles. Profiles may use longer descriptions. |
| Metrics | Never fabricate. Suggest where a metric belongs with an `[X]` slot. |
| XYZ | Score at >= 50% of bullets; flag the rest without failing them. |
| Summary | Optional on the resume (seniors: <= 50 words). Required on Naukri and LinkedIn. |
| Keywords | Map, do not stuff: only skills the candidate can discuss in depth, shown in context. |
| Leadership verbs | Only when the user confirms they led or managed. |

## Seniority adjustments

| Seniority | Experience | Adjustments |
|---|---|---|
| Fresher | < 2 years | Education may come first; projects are required (G1: >= 2 with link, stack and outcome); D1 target 30%; internships, hackathons and coding profiles count under G3 |
| 2-5 years | 24-60 months | One page; Experience first; projects optional but useful for skills the jobs do not show |
| Senior | > 5 years | Up to 2 pages; scope and leadership signals in D3; projects optional; a summary of <= 50 words is acceptable |

## Role packs

The rubric stays the same; each pack tells the judge which evidence, metrics and title
variants count. When the user gives a target role, read the matching pack before judging
D3 and before suggesting JD terms. Build a real pack from 20-30 current JDs when possible:
terms in > 50% of them are core, 20-50% are secondary.

| Role | Expected evidence | Metric vocabulary (D1, D3) | Title variants |
|---|---|---|---|
| Frontend | React/Angular/Vue, TypeScript, accessibility, testing (Jest, Playwright, Cypress), state management, a live demo | Core Web Vitals, load time, bundle size, conversion, a11y issues fixed | Frontend Engineer, UI Engineer, React Developer |
| Backend | A language plus framework, SQL/NoSQL, API design, queues, caching, cloud | Requests/sec, p95/p99 latency, uptime, error rate, cost | Backend Engineer, API Developer, Software Engineer (Backend) |
| Full-stack | Both of the above plus end-to-end ownership of a feature | Feature adoption, release cadence, lead time, users served | Full-Stack Developer, Software Engineer |
| Data analyst | SQL, spreadsheets, BI tools (Power BI, Tableau, Looker), Python or R, named dashboards and stakeholders | Revenue or cost impact, hours saved, decisions supported, report latency | Data Analyst, Business Analyst, BI Analyst |
| Data scientist / ML | Python, scikit-learn/PyTorch/TensorFlow, experiment design, A/B tests, model deployment and monitoring | AUC/F1/RMSE tied to a business metric, lift, inference latency, cost | Data Scientist, ML Engineer, Applied Scientist |
| DevOps / SRE | AWS/Azure/GCP, Terraform, Docker, Kubernetes, CI/CD, observability; certifications weigh more | SLO attainment, MTTR, deploy frequency, change-failure rate, cloud cost saved | DevOps Engineer, SRE, Platform Engineer, Cloud Engineer |
| QA / SDET | Selenium/Playwright/Cypress/Appium, API testing, test strategy, CI integration | Coverage, defect leakage, regression time, flaky-test rate | QA Engineer, SDET, Test Automation Engineer |
| Mobile | Kotlin/Swift or Flutter/React Native, platform APIs, offline storage, store releases, crash reporting | Crash-free sessions, app start time, store rating, installs, release cadence | Android Developer, iOS Developer, Mobile Engineer |

## Score bands

| Total | Band |
|---|---|
| 90-100 | excellent |
| 80-89 | strong |
| 65-79 | needs targeted fixes |
| < 65 | needs major rework |

## Questions for the candidate (not scored)

Ask these instead of guessing:

1. Fold test: if a recruiter read only the left third of the page, would they want to talk to you?
2. Could you talk about every bullet for 60 seconds in an interview?
3. Could you discuss every listed skill in depth? Remove any you could not.
4. Does the first bullet of the latest role work without a summary above it?
5. Are there gaps longer than 3 months that need a one-line note?

## Review output format

1. Score table: category, points, max.
2. What is already right (2-4 items).
3. Violations table: `| # | Check | Location | Current text | Problem | Suggested fix |`.
4. Top 5 fixes, highest gain first (gate first if it failed).
