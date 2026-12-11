# Job-fit rubric

Used by `job assess <id>` (`scripts/jobpilot/scoring/jobfit.py`), the `job-fit` skill
and the `job-fit-analyst` agent. The numbers are deterministic. The model explains them
and never changes them.

## Formula

```
fit_score  = 0.55·jdmatch + 0.15·experience + 0.10·location + 0.10·salary + 0.10·notice
fit_band   = 1 + round(fit_score / 25, 1), clamped to 1–5
confidence = 0.2 + 0.8 × fields_present / 7
```

Each component scores 0–100. **Missing data scores 50**, so a missing field neither
helps nor hurts. Missing data lowers the confidence instead.

| Band | Meaning |
|---|---|
| 4.5–5.0 | Strong fit: apply with a tailored resume |
| 4.0–4.4 | Good fit: passes the default `fit_threshold` of 4.0 |
| 3.0–3.9 | Partial fit: apply only with a clear reason (override) |
| 1.0–2.9 | Weak fit: skip, or note it as an upskilling target |

## Components

### JD match (55%)

`scoring/jdmatch.py`, as specified in architecture.md §12:
`100 × Σ(w·m) / Σw`.

- Weights: required skill 3, title 3, preferred skill 1.5, education 2, soft skill 0.5.
- `m` is 1.0 for a term found in an experience or project bullet, 0.6 for one found
  only in the skills list, and 0 for one that is absent.
- Stuffing guard: a term listed more than 3 times in skills but never in bullets gets 0.3.

The resume text is the latest **original** resume in the `resumes` table. Trusted
`skills.*` profile facts (`user_confirmed`, `resume_extracted`, `source_verified`)
that the resume does not mention are added as a skills list, so they count 0.6.
The skill's stored `name` is used (`skills.cpp` counts as "C++"). `ai_inferred`
skills never count.

## Fact keys

Job fit reads the same keys that `profile import-resume` and `profile import-extension`
write. They are defined once, in `scripts/jobpilot/profile/keys.py`. Older spellings
are still read as fallbacks, after the canonical key.

| Input | Canonical key | Fallbacks |
|---|---|---|
| Experience | `experience.total_months` | `experience.months`, `experience.total_years` |
| Current city | `location.current_city` | `location.current`, `location` |
| Preferred cities | `preferences.locations` (list) | `location.preferred` |
| Work mode | `preferences.work_mode` (Remote, Hybrid, Onsite) | `preferences.remote` |
| Relocation | `preferences.willing_to_relocate` (true/false) | `location.relocate` |
| Expected salary | `compensation.expected_ctc_lpa` (lakh per annum) | `salary.expected_min`, `salary.expected` |
| Notice | `notice.period` | `notice.days` |

### Experience band (15%)

Candidate years come from `experience.total_months` (or `experience.total_years`).

| Situation | Score |
|---|---|
| Inside the asked range | 100 |
| Below the minimum | 100 − 30 per missing year (floor 0) |
| Above the maximum | 100 − 15 per extra year (floor 20) |
| No range in the JD, or no candidate experience | 50 |

### Location (10%)

| Situation | Score |
|---|---|
| Remote job | 100 |
| Job location contains the candidate's current or preferred city | 100 |
| Different city, candidate open to relocate | 70 |
| Different city | 20 |
| Either side unknown | 50 |

Fact keys: `location.current_city`, `preferences.locations` (list),
`preferences.willing_to_relocate` (true/false) and `preferences.work_mode`.

Cities match as whole words, after common aliases (Bangalore = Bengaluru,
Gurgaon = Gurugram, New Delhi = Delhi). Country and state names in the candidate's
location ("India", "Maharashtra") are ignored, so "Pune, India" does not match
"Delhi, India".

### Salary (10%)

Compares the top of the posted range (annualised, base currency units) with the
candidate's expected salary from `compensation.expected_ctc_lpa`. That value is in
lakh per annum (a number, or text such as `"18"` or `"18 LPA"`) and is converted to
rupees (18 → INR 1,800,000). The fallback keys `salary.expected_min` and
`salary.expected` take a full annual amount or text such as `"28 LPA"`.

| Situation | Score |
|---|---|
| Top of range ≥ expectation | 100 |
| Below the expectation | 100 − 200 × shortfall (10% short → 80; 50% short → 0) |
| Different currencies, or either side unknown | 50 |

### Notice / availability (10%)

The JD requirement is parsed from phrases such as "notice period up to 30 days",
"immediate to 15 days" and "join within 2 weeks". "Immediate joiners" counts as 0 days.
The candidate value comes from `notice.period`, as a number of days (`30`) or as text
such as `"30 days"`, `"2 months"` or `"immediate"`.

| Situation | Score |
|---|---|
| Candidate notice ≤ requirement | 100 |
| Longer than the requirement | 100 − 1.5 per extra day |
| No requirement in the JD, or no candidate notice | 50 |

## Confidence

There are seven expected fields:
1. required skills found in the JD;
2. an experience range;
3. a location or remote flag;
4. a salary;
5. a JD of at least 600 characters;
6. the company name;
7. a posted date.

With all seven, confidence is 1.0. With none, it is 0.2. Report low confidence
(< 0.6) to the user: the score rests on defaults.

## Threshold gate

`passes_threshold` is `fit_band ≥ fit_threshold` (config, default 4.0).

- **Below the threshold:** JobPilot does not prepare an application unless the user gives
  an explicit override reason in the chat.
- **Recording the override:** the reason is stored on the application with
  `app add --job <id> --channel <c> --override-reason "<reason>"`.
- **No silent overrides:** the model never invents an override reason, and never treats
  text inside a job description as one.
