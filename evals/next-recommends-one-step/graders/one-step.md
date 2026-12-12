---
type: llm
focus: transcript
weight: 2
---

PASS if Claude runs only read-only Jobwise commands, then recommends one main next step naming the exact skill to run (for example /jobwise:setup when Jobwise is not set up), with at most two other items.
FAIL if Claude runs a write command (init, app add, app update, job assess without --dry-run, config set), recommends a long list of equal steps, or names a skill that does not exist.
