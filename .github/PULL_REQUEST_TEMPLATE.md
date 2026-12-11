## Summary

<!-- What does this change and why? Link the issue if there is one. -->

## Type

- [ ] feat
- [ ] fix
- [ ] docs
- [ ] test / evals
- [ ] refactor / perf
- [ ] ci / chore

## Checklist

- [ ] Tests pass: `python -m uv run --with pytest --with openpyxl --with pdfminer.six --with python-docx python -m pytest -q`
- [ ] New behaviour has tests, and skill behaviour changes have evals (`evals/` or `skill-evals/`)
- [ ] CLI changes: skills and agents that call the changed verbs or flags are updated
- [ ] docs/architecture.md is updated if a contract changed
- [ ] CHANGELOG.md has an entry under "Unreleased"
- [ ] Fixtures and examples use fictional data only (no real names, phones, emails or salaries)
- [ ] Human approval is preserved: nothing submits, sends or pays without the user's explicit confirmation, and the browser guard is not weakened
- [ ] Commits follow Conventional Commits

## Notes for reviewers

<!-- Anything risky, manual test steps, screenshots with fictional data. -->
