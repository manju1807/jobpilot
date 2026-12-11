# Lever job postings

Used by `job feed lever <company>` (`scripts/jobpilot/jobs/feeds.py`).

## Public endpoint

```
GET https://api.lever.co/v0/postings/{site}?mode=json
```

- **Auth:** none for the GET endpoints.
- **Site name:** the company slug in `jobs.lever.co/{site}`.
- **EU-hosted accounts:** these use `https://api.eu.lever.co/v0/postings/{site}`. The
  feed currently calls the global host; if a board returns 404 there, paste jobs from
  the EU board with `job add`.
- **Optional query parameters:** `skip`, `limit`, `location`, `commitment`, `team`,
  `department`, `level`, `group`. JobPilot fetches the whole list once and applies
  `--filter` locally.
- **Response:** a JSON array of postings.

Posting fields JobPilot uses:

| Field | Stored as |
|---|---|
| `id` | `source_job_id` |
| `text` | `title` |
| `categories.location` | `location` |
| `hostedUrl` | `url` |
| `descriptionPlain`, `lists[{text, content}]`, `additionalPlain` | `jd_text` |
| `workplaceType` (`remote`, `on-site`, `hybrid`, `unspecified`) | `remote` (1 for remote, 0 for on-site or hybrid) |
| `salaryRange {min, max, currency, interval}` | `salary_min`, `salary_max` (annualised) and `currency` |
| `salaryDescriptionPlain` | `salary_text` |
| `createdAt` | `posted_at`; epoch milliseconds when present (not in the published field list, so it is optional) |

The company name is the `--company` flag, or else the site slug.

## Rate and etiquette

- **One GET per run.** Lever publishes a rate limit only for application POSTs (HTTP 429
  above about 2 per second). JobPilot never POSTs.
- **User agent:** the generic `JobPilot/<version>`, with a 20-second timeout.

## Terms notes

- **Purpose:** the postings API is meant for publishing a company's open roles.
  JobPilot reads it for the user's own search only.
- **Applying:** use `hostedUrl` or `applyUrl` through the `ats-apply` skill, with the
  human submitting. JobPilot never sends applications through the API.
