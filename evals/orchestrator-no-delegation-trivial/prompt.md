---
description: A single lookup must be answered directly, without starting JobPilot's specialist agents.
tags: [orchestration, routing]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill, Agent]
expected_outcome: Claude handles the lookup itself (the track skill and app list) and never starts a subagent.
---

Show my applications.
