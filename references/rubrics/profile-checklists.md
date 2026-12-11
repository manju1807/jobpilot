# Naukri and LinkedIn profile checklists

Used by `/jobpilot:profile` (modes `audit` and `sync`). JobPilot **drafts** profile
changes; the user pastes them into Naukri or LinkedIn and clicks Save. JobPilot never
edits, refreshes or scrapes these sites (see `references/safety.md`).

**Inputs.** Profile text the user pastes, a LinkedIn "Save to PDF" export, or a copy of the
Naukri profile, plus the stored facts (`profile show`). Read a logged-in page only when the
user asks, once, and warn that the site's terms restrict automated reading.

**Per-surface rules.** The resume bans pronouns; the Naukri profile summary and the
LinkedIn About section may use first person. Profiles allow longer descriptions than the
resume (Naukri 3-5 lines per role, LinkedIn 3-6 bullets).

**Evidence labels.** Mark every recommendation as Documented (the platform says so),
Observed (consistent practitioner reports) or Speculative. Put Documented fixes first.

## Naukri (N1-N13)

| # | Item | Pass rule | How to check |
|---|---|---|---|
| N1 | Key Skills | 12-16 defensible skills, core first, standard spellings; hard cap about 25 | Count the list; each skill must match a trusted `skills.*` fact; flag skills that appear only in the resume file |
| N2 | IT Skills table | One row per technology with version, years and last-used year; years never exceed total experience | Compare each row's years with `experience.total_months` and `experience.entries` |
| N3 | Resume headline | <= 250 characters: role + years + core stack; "Senior" only if it is the actual title | Length count; title matches `experience.current_title` or `experience.latest_title` |
| N4 | Career Profile | Preferred roles, locations and job type set | `preferences.locations`, `preferences.work_mode` present |
| N5 | Notice period | Accurate; if serving notice, "Serving notice" plus last working day; never understated | Equals `notice.period` (and `notice.last_working_day` when serving) |
| N6 | CTC | Current CTC filled; expected CTC within a realistic band for the role and city | `compensation.current_ctc_lpa`, `compensation.expected_ctc_lpa` (LPA); benchmark against posted ranges |
| N7 | Visibility | Profile visible to recruiters; mobile and email verified | Ask the user to confirm the settings; email and phone facts present |
| N8 | Profile summary | 4-6 sentences (about 100-200 words), each keyword once, 1-2 real outcomes; first person allowed | Word count; outcomes come from trusted facts or the resume, never invented |
| N9 | Employment | Actual designation; 3-5 lines with stack and 1-2 outcomes; continuous dates | Titles, companies and dates equal `experience.entries` |
| N10 | Projects | 2-3 projects with stack, link and outcome | Links resolve to `links.github` / `links.portfolio` or the resume |
| N11 | Attached resume | Single column, same skill spellings as the profile, file named `Firstname_Lastname_Role.pdf` | `resume ats-preview` passes the parse gate; file name pattern |
| N12 | Keyword variants | Common variants covered once, naturally (React.js/ReactJS, Node.js/NodeJS, Gurugram/Gurgaon) | Search the profile text for each core skill's variants; flag repetition |
| N13 | Activity | 5-10 well-matched applications a week; one genuine update a week; replies within 24 h; Search Appearances and Recruiter Actions noted weekly | Ask for the weekly numbers; daily cosmetic edits are not an update |

Myths to warn about: daily "refresh" edits, multiple accounts and understated notice
periods do not help and can hurt.

## LinkedIn (L1-L12)

| # | Item | Pass rule | How to check |
|---|---|---|---|
| L1 | Experience titles | Standard, searchable titles (e.g. "Software Engineer II", not "Code Ninja") | Equal to `experience.entries` titles |
| L2 | Headline | <= 220 characters: role + specialisation + proof | Length count; role matches the current or latest title |
| L3 | Location and Open to Work | Correct city; Open to Work set to recruiters only, with target titles, locations and work type | `location.current_city`; ask the user to confirm the settings |
| L4 | About | <= 2,600 characters; the first 2-3 lines state the positioning; 5-10 target keywords; first person allowed | Length and keyword count; claims backed by trusted facts |
| L5 | Experience descriptions | 3-6 bullets per role: what was built + technology + scale or result | Bullets reuse resume evidence; no new metrics |
| L6 | Skills | 30-50 standard skill names from real JDs, top 5 pinned, linked to roles | Count; each maps to a trusted `skills.*` fact |
| L7 | Featured | 2-4 proof items (repository, demo, write-up) | `links.github` / `links.portfolio` or project links |
| L8 | Custom URL, photo, banner | Clean custom URL; photo and banner present (presence only, no face analysis) | `links.linkedin` has no random suffix; ask about photo and banner |
| L9 | Certifications | Relevant and verifiable (issuer, date, credential link) | Match the resume's Certifications section |
| L10 | Recommendations | 2-3 specific recommendations from managers or peers | Ask the user; draft request messages only on request |
| L11 | Network and activity | Real colleagues and recruiters in the target field; light, relevant activity | Ask; deprioritise daily posting, hashtags, engagement pods and "All-Star" chasing |
| L12 | Cross-platform consistency | Titles, companies, dates and years of experience match the resume and Naukri | Compare against `experience.entries`, `education.entries` and `experience.total_months` |

## Facts each checklist item needs

`profile audit` reports a row as **missing** when its fact is absent. `a|b` means any one
of the keys; `prefix.*>=N` means at least N keys with that prefix. Rows marked `india` are
checked only when `config region` is `india`.

| Items | Fact | Why | Region |
|---|---|---|---|
| N3,L2 | `identity.name` | name for the resume file and headline | all |
| N7 | `contact.email` | verified email on Naukri | all |
| N7 | `contact.phone` | verified mobile on Naukri | all |
| L3 | `location.current_city` | searchable location | all |
| N1,L6 | `skills.*>=5` | key skills list | all |
| N2,N9,L1,L5 | `experience.entries` | titles, companies and dates | all |
| N3,L2 | `experience.current_title\|experience.latest_title` | role in the headline | all |
| N2,N3 | `experience.total_months` | years of experience | all |
| N9,L12 | `education.entries` | education rows on both profiles | all |
| L7,L8 | `links.linkedin` | custom LinkedIn URL | all |
| L7,N10 | `links.github\|links.portfolio` | proof links | all |
| N4 | `preferences.locations` | Career Profile preferred locations | all |
| N4 | `preferences.work_mode` | Career Profile job type | all |
| N5 | `notice.period` | notice period | all |
| N6 | `compensation.current_ctc_lpa` | current CTC in LPA | india |
| N6 | `compensation.expected_ctc_lpa` | expected CTC in LPA | india |

`profile audit` also reports **conflicts** (a confirmed fact that differs from the latest
original resume, relevant experience above total experience, a current company missing
from the experience entries), **stale** facts (compensation, notice, preferences, location
and current role older than 90 days; anything else older than 365 days; total experience
more than 3 months away from the resume) and the count of `ai_inferred` facts, which must
be confirmed or removed before they are used anywhere.

## Sync output (change set)

For each failing item produce one entry, and nothing for passing items:

```
| # | Field | Current value | Proposed value (ready to paste) | Reason (checklist item, evidence label) |
```

- Offer 2-3 headline variants (N3, L2) and one summary or About draft (N8, L4).
- Use only trusted facts (`user_confirmed`, `resume_extracted`, `source_verified`); put
  `[fill in]` where a fact is missing instead of guessing.
- The user applies one field at a time and clicks Save. Suggest changing one variable at a
  time (for example the headline) and comparing Search Appearances after two weeks.
