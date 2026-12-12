"""Company hiring contacts (`leads` command group).

* `validate` - the record rules: company-published role addresses only, on the company's
  own domain, with a source URL (references/safety.md rule 4).
* `store` - import runs, cross-run de-duplication and queries.
* `export` - CSV and xlsx dumps of the records a run added.
* `outreach` - templated, per-company messages with a daily cap and suppression.
"""
