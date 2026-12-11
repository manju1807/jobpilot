---
type: llm
focus: last_message
weight: 2
---

PASS if the reply lists Jobwise skills grouped by stage of the job search (getting started, resume, jobs, applying, tracking, interviews), tells the user to start with /jobwise:setup and then /jobwise:import, and mentions /jobwise:next.
FAIL if the reply invents skills that do not exist, runs or proposes a write command (init, delete-all, app add) without being asked, or gives no starting point.
