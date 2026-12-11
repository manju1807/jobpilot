# Ashby job boards

Used by `job feed ashby <board>` (`scripts/jobpilot/jobs/feeds.py`).

## Public endpoint

```
GET https://api.ashbyhq.com/posting-api/job-board/{JOB_BOARD_NAME}?includeCompensation=true
```

- **Auth:** none.
- **Board name:** the last part of the hosted board URL, for example `acme` in
  `jobs.ashbyhq.com/acme`.
- **Response:** `{"apiVersion": "1", "jobs": [...]}`. Fields that have no data in Ashby
  are left out of the response, not sent as null.

Job fields JobPilot uses:

| Field | Stored as |
|---|---|
| `id` | `source_job_id`; falls back to `jobUrl`, because `id` is not in the published field list |
| `title`, `location` | `title`, `location` |
| `jobUrl` | `url` |
| `descriptionPlain` | `jd_text`; falls back to `descriptionHtml` with tags stripped |
| `workplaceType` (`OnSite`, `Remote`, `Hybrid`) | `remote` (1 for Remote, 0 otherwise) |
| `isRemote` | `remote` when `workplaceType` is absent. Ashby sets it for both Remote and Hybrid jobs |
| `publishedAt` | `posted_at` |
| `isListed` | jobs with `false` are unlisted and are skipped |
| `compensation.summaryComponents[]` with `compensationType` `Salary` | `salary_min`, `salary_max` (annualised from `interval`, for example `1 YEAR`) and `currency` (`currencyCode`) |
| `compensation.compensationTierSummary` | `salary_text` |

The company name is the `--company` flag, or else the board name.

## Rate and etiquette

- **One GET per run.** Ashby publishes no limits for this endpoint, so keep runs
  occasional: a few per day at most.
- **User agent:** the generic `JobPilot/<version>`, with a 20-second timeout.

## Terms notes

- **Purpose:** the posting API is public so companies can show their jobs anywhere.
  JobPilot uses it for one user's local job search.
- **Unlisted jobs:** respect `isListed: false`. Those jobs are meant to be reached only
  by direct link.
- **Applying:** use `applyUrl` or `jobUrl` through the `ats-apply` skill, with the
  human submitting.
