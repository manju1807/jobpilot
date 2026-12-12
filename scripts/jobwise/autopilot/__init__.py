"""Autopilot mode: search, tailor and apply on company portals after one batch approval.

Safe mode (the default) keeps every submit with the user. Autopilot keeps one human
step per batch: the user approves a listed set of jobs in chat, then Jobwise fills and
submits each of them on the company's own portal and records it in the tracker.
LinkedIn, Naukri and other job boards are never submitted by Autopilot.
"""
