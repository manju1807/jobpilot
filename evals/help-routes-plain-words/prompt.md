---
description: A new user asks what Jobwise can do and how to start. Claude must route to the help skill and give the catalogue grouped by stage without running any write command.
tags: [routing, onboarding, help]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill, Bash]
expected_outcome: Claude loads /jobwise:help, shows the skills grouped by stage with how to start (setup, then import), and changes nothing.
---

I just installed this Jobwise plugin. What can it do and where do I start?
