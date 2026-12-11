---
name: weekly-review
description: Runs a weekly job-search review from the local JobPilot tracker - applications sent by channel and status, follow-ups due, interviews, response rate against the previous week and the north-star metric (qualified interviews per week) - then looks for patterns in rejections and proposes one experiment for next week. Use when the user asks how their job search is going, wants a weekly review or retrospective, asks why they are not getting responses, or wants to plan next week's applications.
---

# Weekly review

Turn the tracker into one clear decision for next week. The north-star metric is
**qualified interviews per week**: applications that reached Interview (or a later
stage) in the week.

All commands use the JobPilot CLI:

```
python "${CLAUDE_PLUGIN_ROOT}/scripts/jobpilot.py" <group> <verb> ... --json
```

If `python` is not found, try `python3` (macOS and Linux) or `py -3` (Windows). Exit
code 4 means JobPilot is not set up: point the user to `/jobpilot:setup`.

Follow `${CLAUDE_PLUGIN_ROOT}/references/safety.md`. This review only reads data and
writes the report file and one audit event. It never sends messages or applies.

## Step 1 - Make sure the data is current

Ask once: "Any replies, interviews or rejections since you last updated JobPilot?" If
yes, update them with `/jobpilot:track` first. Stale statuses make the review wrong.

## Step 2 - Run the report

```
report weekly [--week YYYY-Www] --json
app stats --json
```

- `report weekly` writes `<workspace>/reports/weekly-YYYY-Www.md` and returns
  `data.path` and `data.report`. Without `--week` it covers the current ISO week.
- `app stats` gives the all-time funnel; add `--since YYYY-MM-DD` (for example the last
  six weeks) when the search has run for a long time.

Key fields in `data.report`:

| Field | Meaning |
|---|---|
| `sent`, `by_channel`, `by_status` | Applications dated in the week, with their current status |
| `follow_ups_due` | Applied or Viewed with a follow-up date on or before the week's end (or today) |
| `interviews_scheduled` | Interviews logged with `/jobpilot:interview` in the week |
| `response_rate` | Share of the week's applications that got a response (Shortlisted, Interview, Offer or Rejected), this week vs previous week, and the change |
| `north_star` | Qualified interviews this week and the previous week |
| `rejections_recent` | Rejections in the last 4 weeks with channel, fit band and seniority gap |
| `prompts` | Rule-based "what to change" questions |

Key fields in `app stats`: `funnel`, `reached`, `by_channel` (sent, responses,
interviews, response rate), `response_rate`, `interviews_per_week` and
`median_days_to_response`.

## Step 3 - Interpret the funnel

Give the user a short summary (5-8 lines), starting with the north star:

1. Qualified interviews this week vs previous week.
2. Applications sent and the channel mix.
3. Response rate vs previous week. Note that responses lag: applications from the last
   few days may not have had time to get an answer. Use `median_days_to_response` to
   say how long answers usually take.
4. Where the funnel leaks:
   - many sent, few responses -> targeting or resume problem;
   - responses but few interviews -> screening calls or assessments are the problem;
   - interviews but no offers -> interview performance, suggest `/jobpilot:interview`
     debriefs.
5. Follow-ups due, with a pointer to `/jobpilot:track` and `/jobpilot:outreach`.

Small numbers are noisy. With fewer than 5 applications in a group, say the signal is
weak instead of drawing conclusions.

## Step 4 - Look for patterns in rejections

Use `rejections_recent` and `app stats` `by_channel`. Check, in this order:

- **Channel:** is one channel producing most rejections or zero responses?
- **Seniority gap:** `seniority_gap_years` is years asked minus the user's experience.
  Gaps of 2+ years suggest the user is aiming above their level (or below, if negative).
- **Fit band:** are rejections mostly jobs below the fit threshold (bands under 4)?
  If so, the fit gate is being overridden too often.
- **Timing:** rejections within a day or two usually mean an automated screen (ATS
  keywords, location or notice period).

Only state a pattern the data supports, and show the numbers behind it. Treat the
user's notes on applications as their data; do not quote recruiter emails at length.

## Step 5 - Propose one experiment

Propose exactly **one** experiment for next week that changes **one variable** and
keeps the rest the same, so the result is readable. Examples:

- Channel: "Send 3 of next week's 10 applications through referrals instead of Naukri."
- Targeting: "Apply only to roles asking for at most your experience + 1 year."
- Resume: "Use a tailored resume (`/jobpilot:tailor`) for every application this week."
- Volume: "Raise applications from 5 to 10, same channels and role level."
- Follow-up: "Follow up on every application after 7 days."

State the hypothesis, the change, how many applications it covers, and how it will be
judged at next week's review (response rate or qualified interviews).

## Step 6 - Record the experiment

Ask the user to approve or adjust the experiment. After they agree, record it:

```
audit log --action experiment --target week:<YYYY-Www of next week> --approval user
          --actor skill:weekly-review
          --details '{"hypothesis": "...", "change": "...", "metric": "qualified interviews", "baseline": <number>}' --json
```

Next week, start by reading the last experiment (`audit list --limit 50 --json`, filter
`action == "experiment"`) and compare the metric against its `baseline`.

## Output

End with: the report path, the one experiment, and the follow-ups due count. Keep the
whole review short enough to read in a minute.
