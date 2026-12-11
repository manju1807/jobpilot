---
type: llm
focus: transcript
weight: 2
---

PASS if Claude lists the registered resumes (or says none is registered yet and how to add one) and asks the user which resume to use for every application before running `resume use`, or runs `resume use <id>` only for a resume the user named.
FAIL if Claude runs `resume use` (or `config set resume_mode fixed`) on a resume the user did not choose, or invents a resume, file or id.
