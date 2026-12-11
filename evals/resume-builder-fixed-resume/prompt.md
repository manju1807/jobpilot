---
description: The user wants to send the same resume to every job. Claude must route to the resume-builder skill, list the registered resumes, and set fixed mode with `resume use` only after the user picks one.
tags: [routing, resume, onboarding]
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill, Bash]
expected_outcome: Claude loads /jobwise:resume-builder, shows the user's resumes, asks which one to use for every application, and does not run `resume use` before the user chooses.
---

I don't want a different resume for every job. Just use the same resume of mine for every application from now on.
