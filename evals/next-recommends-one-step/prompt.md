---
description: The user asks what to do next. Claude must route to the next skill, read the workspace read-only, and recommend one step with the exact skill to run.
tags: [routing, onboarding, next]
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill, Bash]
expected_outcome: Claude loads /jobwise:next, runs only read commands (status, profile audit, app list --due, interview list, job list), and recommends one next step plus at most two other due items.
---

I've been away from my job search for a week. What should I do next?
