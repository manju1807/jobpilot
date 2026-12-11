"""Offline fakes for package B tests: a urlopen stand-in and sample board payloads.

Tests never touch the network: `install_urlopen` replaces the fetch opener
with a function that serves canned bodies by URL and records each request.
All companies, people and URLs here are fictional.
"""

from __future__ import annotations

import io
import json
import urllib.error
from email.message import Message


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, content_type: str):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


PUBLIC_TEST_ADDRESS = "93.184.215.14"  # any public address: tests never connect


def install_urlopen(monkeypatch, routes: dict) -> list:
    """Serve ``routes`` {url: (body, content_type) | int status}; return the request log.

    Replaces the opener in jobs/fetch.py and its DNS lookup, so every host counts as
    public and nothing touches the network.
    """
    calls: list = []

    def fake_urlopen(request, timeout=None, deadline=None):
        url = request.full_url
        calls.append({"url": url, "headers": dict(request.header_items()), "timeout": timeout})
        route = routes.get(url)
        if route is None or isinstance(route, int):
            code = route or 404
            raise urllib.error.HTTPError(url, code, "error", hdrs=None, fp=None)
        body, content_type = route
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode("utf-8")
        return FakeResponse(data, content_type)

    monkeypatch.setattr("jobpilot.jobs.fetch._open_url", fake_urlopen)
    monkeypatch.setattr("jobpilot.jobs.fetch.resolve_addresses", lambda host, port: [PUBLIC_TEST_ADDRESS])
    return calls


GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards/examplegh/jobs?content=true"
LEVER_URL = "https://api.lever.co/v0/postings/examplelever?mode=json"
ASHBY_URL = "https://api.ashbyhq.com/posting-api/job-board/exampleashby?includeCompensation=true"

GREENHOUSE_PAYLOAD = {
    "jobs": [
        {
            "id": 4001, "internal_job_id": 77, "title": "Senior Backend Engineer",
            "updated_at": "2026-12-05T10:00:00-05:00", "location": {"name": "Remote - US"},
            "absolute_url": "https://boards.greenhouse.io/examplegh/jobs/4001",
            "content": "&lt;h3&gt;Requirements&lt;/h3&gt;&lt;ul&gt;&lt;li&gt;5+ years of experience with Python"
                       "&lt;/li&gt;&lt;li&gt;PostgreSQL&lt;/li&gt;&lt;/ul&gt;&lt;p&gt;Salary: $150,000 - $180,000 per year&lt;/p&gt;",
            "departments": [{"id": 1, "name": "Engineering"}], "offices": [],
        },
        {
            "id": 4002, "title": "Product Designer", "updated_at": "2026-12-01T10:00:00Z",
            "location": {"name": "Berlin"}, "absolute_url": "https://boards.greenhouse.io/examplegh/jobs/4002",
            "content": "&lt;p&gt;Design with Figma.&lt;/p&gt;",
        },
    ],
    "meta": {"total": 2},
}

LEVER_PAYLOAD = [
    {
        "id": "a1b2c3", "text": "Data Engineer", "hostedUrl": "https://jobs.lever.co/examplelever/a1b2c3",
        "categories": {"location": "Bengaluru", "commitment": "Full-time", "team": "Data"},
        "workplaceType": "hybrid", "createdAt": 1764892800000,
        "descriptionPlain": "Build pipelines. 3-6 years of experience.",
        "lists": [{"text": "Requirements", "content": "<li>Spark</li><li>Airflow</li>"}],
        "additionalPlain": "Notice period: up to 30 days.",
        "salaryRange": {"min": 200000, "max": 250000, "currency": "INR", "interval": "per-month-salary"},
    },
    {
        "id": "d4e5f6", "text": "Support Specialist", "hostedUrl": "https://jobs.lever.co/examplelever/d4e5f6",
        "categories": {"location": "Remote"}, "workplaceType": "remote",
        "descriptionPlain": "Help customers.",
    },
]

ASHBY_PAYLOAD = {
    "apiVersion": "1",
    "jobs": [
        {
            "id": "ash-1", "title": "Frontend Engineer", "location": "Toronto", "isListed": True,
            "isRemote": False, "workplaceType": "OnSite", "descriptionPlain": "React and TypeScript. 2+ years.",
            "publishedAt": "2026-11-28T09:00:00.000+00:00", "jobUrl": "https://jobs.ashbyhq.com/exampleashby/ash-1",
            "compensation": {
                "compensationTierSummary": "CA$110K - CA$130K",
                "summaryComponents": [{"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "CAD",
                                       "minValue": 110000, "maxValue": 130000}],
            },
        },
        {"id": "ash-2", "title": "Hidden Role", "location": "Toronto", "isListed": False, "descriptionPlain": "x"},
        {"title": "Remote Writer", "location": "Anywhere", "isRemote": True,
         "descriptionHtml": "<p>Write docs.</p>", "jobUrl": "https://jobs.ashbyhq.com/exampleashby/ash-3"},
    ],
}
