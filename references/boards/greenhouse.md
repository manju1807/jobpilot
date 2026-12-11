# Greenhouse job boards

Used by `job feed greenhouse <board>` (`scripts/jobpilot/jobs/feeds.py`).

## Public endpoint

```
GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true
```

- **Auth:** none. The Job Board API GET endpoints are public; only application
  submission (POST) needs a key, and JobPilot never submits through the API.
- **Board token:** the last part of the hosted board URL, for example `acmeco` in
  `boards.greenhouse.io/acmeco` or `job-boards.greenhouse.io/acmeco`.
- **Response:** `{"jobs": [...], "meta": {"total": n}}`.

Job fields JobPilot uses:

| Field | Stored as |
|---|---|
| `id` | `source_job_id` |
| `title` | `title` |
| `location.name` | `location` |
| `absolute_url` | `url` |
| `content` | `jd_text`, after HTML-entity decoding and tag stripping (Greenhouse entity-encodes the HTML) |
| `first_published` | `posted_at`; falls back to `updated_at`, and `posted_text` says which |
| `company_name` | `company`, only on single-job responses; otherwise `--company` or the board token |

Also present but unused: `internal_job_id`, `requisition_id`, `language`, `metadata`,
`departments`, `offices`.

Experience, salary and remote are parsed from the JD text, because the list endpoint
has no structured pay field.

## Rate and etiquette

- **One request per feed run.** `?content=true` returns every job with its description,
  so there is no per-job follow-up request.
- **Rate limits:** Greenhouse says requests "may be rate limited" without publishing
  limits. Run a board at most a few times a day; feeds rarely change faster.
- **User agent:** the generic `JobPilot/<version>`, with a 20-second timeout.

## Terms notes

- **Purpose:** the Job Board API exists so that anyone can show a company's public job
  listings. JobPilot reads them for one user's personal job search and stores them
  locally.
- **Applying:** use the posting's `absolute_url`. Applications go through the
  `ats-apply` skill with the human submitting; never through the API.
- **No resale:** do not republish or resell scraped listings.
