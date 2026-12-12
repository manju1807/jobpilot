"""Autopilot gate: the narrow set of guard prompts an approved Autopilot batch may skip.

In safe mode (the default) this module never changes a decision. In Autopilot mode the
user types "yes, apply batch N" in chat (recorded by the UserPromptSubmit hook, see
``hooks/approval_prompt.py``) and ``autopilot approve N`` then writes
``<state>/autopilot-session.json``::

    {"batch_id": 3, "expires_at": "...",
     "current": {"item_id": 7, "job_id": 12, "started_at": "...",
                 "allowed_hosts": ["careers.acme.com", "acme.com"],
                 "resume_path": "C:/.../resume-acme.pdf", "resume_sha256": "..."}}

The PostToolUse audit hook records the page the browser reports in
``<state>/autopilot-page.json`` (``{"item_id", "started_at", "host", "ts"}``), read only
from the ``- Page URL:`` header line of page-state tools (never from page content,
scripts, console or network output), and clears it when a tool leaves the page unknown.

A guard "ask" becomes "no decision" only when every one of these holds:

* config ``run_mode`` is ``autopilot``;
* the session file is readable, unexpired (at most 12 hours ahead) and has a current item;
* the page record is for that same item start, at most 5 minutes old, and its host is
  not a job board and is one of the item's allowed hosts;
* the prompt is one of: a click whose label is exactly a submit-flow label ("Submit
  application", "Next", "Save and continue", ...); a form fill whose only problems are
  readable checkbox or radio fields that are not demographic, data-sharing, contact or
  marketing opt-ins; an upload of exactly the item's resume file, unchanged since the
  item started; or the autofill extension's shortcut (Ctrl+Shift+F).

Everything else still asks or is denied: password, one-time code and card fields, Enter
key presses, page scripts, dialogs, unreadable labels, navigation problems, email sends.
Any error reading the files leaves the decision unchanged (fail closed).

Standard library only, no package-relative imports: the guard runs it as a plain script.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit

SESSION_FILE = "autopilot-session.json"
PAGE_FILE = "autopilot-page.json"
APPROVAL_FILE = "autopilot-approval.json"
CONFIG_FILE = "config.json"
STATE_ENV = "JOBWISE_STATE"
DEFAULT_STATE_NAME = ".jobwise"
MAX_APPROVAL = timedelta(hours=12, minutes=5)
PAGE_TTL = timedelta(minutes=5)

# Decision kinds the guard tags on prompts Autopilot may skip.
KIND_SUBMIT_CLICK = "submit_click"
KIND_CHOICE_FIELD = "choice_field"
KIND_UPLOAD = "upload"
KIND_KEY_COMBO = "key_combo"

# Job boards: Autopilot never submits on these (their terms forbid automated applying).
JOB_BOARD_SUFFIXES = (
    "linkedin.com", "lnkd.in", "naukri.com", "indeed.com", "indeed.co.in", "glassdoor.com",
    "glassdoor.co.in", "monster.com", "monsterindia.com", "foundit.in", "shine.com",
    "timesjobs.com", "iimjobs.com", "hirist.tech", "hirist.com", "instahyre.com", "cutshort.io",
    "internshala.com", "wellfound.com", "angel.co", "ziprecruiter.com", "apna.co", "workindia.in",
)
# Applicant-tracking systems that host company application forms.
ATS_SUFFIXES = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "myworkdaysite.com",
    "workable.com", "smartrecruiters.com", "icims.com", "jobvite.com", "bamboohr.com",
    "recruitee.com", "breezy.hr", "teamtailor.com", "keka.com", "darwinbox.in", "zohorecruit.com",
    "zohorecruit.in", "freshteam.com", "successfactors.com", "successfactors.eu", "taleo.net",
    "personio.de", "personio.com", "pinpointhq.com",
)
# Shared hosting: a registrable domain here belongs to many unrelated sites.
SHARED_HOSTING_SUFFIXES = (
    "vercel.app", "netlify.app", "github.io", "gitlab.io", "pages.dev", "web.app",
    "firebaseapp.com", "herokuapp.com", "azurewebsites.net", "cloudfront.net", "amazonaws.com",
    "blogspot.com", "wordpress.com", "wixsite.com", "squarespace.com", "notion.site",
    "google.com", "oraclecloud.com", "onrender.com", "fly.dev", "glitch.me", "replit.app",
)
# Exact click labels Autopilot may click through (after normalising; " button" or " link"
# may follow). Anything else, including "Apply with LinkedIn" or "Accept all", still asks.
FLOW_LABELS = frozenset({
    "submit", "submit application", "submit my application", "submit your application",
    "send application", "apply", "apply now", "apply for this job", "apply for this position",
    "next", "next step", "next page", "continue", "save and continue", "save & continue",
    "save and next", "review", "review application", "review and submit", "finish", "done",
    "complete", "complete application", "confirm and submit", "i agree", "agree",
})
# Labels skipped only on the item's own LinkedIn or Naukri job page (Easy Apply; the
# questionnaire's Save). On any other page, including profile and settings, they ask.
BOARD_FLOW_LABELS = frozenset({"easy apply", "save"})
# Job boards an approved item may be on (LinkedIn Easy Apply, Naukri Apply), and their
# one allowed host; every other job board never skips a prompt.
AUTOPILOT_BOARDS = ("linkedin.com", "naukri.com")
BOARD_MAIN_HOSTS = {"linkedin": "www.linkedin.com", "naukri": "www.naukri.com"}
LINKEDIN_VIEW_RE = re.compile(r"^/jobs/view/(?:[^/?#]*-)?(\d{6,})/?$")
LINKEDIN_JOBS_RE = re.compile(r"^/jobs/[^?#]*$")
NAUKRI_JOB_RE = re.compile(r"^/job-listings-[a-z0-9-]*?-?(\d{6,})/?$", re.IGNORECASE)
LABEL_SUFFIX_RE = re.compile(r"\s+(button|link)$")
# Checkbox and radio labels that still ask: demographic questions, data sharing, contact
# and marketing opt-ins, and cookie choices stay the user's.
CHOICE_NEVER = re.compile(
    r"(cookie|subscribe|newsletter|marketing|promotional|talent[\s_-]?(community|network|pool)"
    r"|share|partner|third[\s_-]?part|whatsapp|sms|text message|alert|contact me|call me|follow"
    r"|connect|recruiters? (can|may|to) see|open to work|visib|profile|network|notif|update my|public"
    r"|i authori[sz]e|background[\s_-]?(check|verification|screening)|data transfer|gender|sex\b|race"
    r"|ethnic|disab|veteran|religio|caste"
    r"|pronoun|orientation|marital|age range|date of birth)"
)
CHOICE_TYPES = frozenset({"checkbox", "radio"})
EXTENSION_SHORTCUTS = frozenset({
    "control+shift+f", "control+shift+keyf", "controlormeta+shift+f", "controlormeta+shift+keyf",
    "meta+shift+f", "meta+shift+keyf", "ctrl+shift+f",
})
# Tools whose reply starts with the browser's own page state header.
PAGE_STATE_TOOLS = frozenset({
    "navigate", "navigate_page", "new_page", "navigate_back", "click", "type", "fill_form",
    "select_option", "press_key", "file_upload", "snapshot", "hover", "wait_for",
})
PAGE_URL_LINE_RE = re.compile(r"^- Page URL: (\S+)[ \t]*$", re.MULTILINE)
HEADER_END_RE = re.compile(r"^(- Page Snapshot|```)", re.MULTILINE)
SAFE_SCHEMES = ("http", "https")


def state_dir(env: Mapping[str, str]) -> Path:
    value = env.get(STATE_ENV, "").strip()
    return Path(os.path.expandvars(value)).expanduser() if value else Path.home() / DEFAULT_STATE_NAME


def host_of(url: Any) -> str:
    """The lower-case host of an http(s) URL ("" for anything else)."""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    if parts.scheme.lower() not in SAFE_SCHEMES:
        return ""
    return (parts.hostname or "").lower().rstrip(".")


def host_matches(host: str, suffixes) -> bool:
    host = (host or "").lower().rstrip(".")
    return bool(host) and any(host == s or host.endswith("." + s) for s in suffixes if s)


def is_job_board(host: str) -> bool:
    return host_matches(host, JOB_BOARD_SUFFIXES)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, value: dict) -> bool:
    """Atomic write with a unique temp name (parallel hooks must not clobber each other)."""
    try:
        fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(value) + "\n")
        os.replace(tmp, path)
    except OSError:
        return False
    return True


def _parse_time(value: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def autopilot_on(env: Mapping[str, str]) -> bool:
    config = _read_json(state_dir(env) / CONFIG_FILE)
    return isinstance(config, dict) and config.get("run_mode") == "autopilot"


def current_item(env: Mapping[str, str], now: datetime | None = None) -> dict | None:
    """The item an active, approved batch is working on, or None."""
    data = _read_json(state_dir(env) / SESSION_FILE)
    if not isinstance(data, dict):
        return None
    now = now or datetime.now(timezone.utc)
    expires = _parse_time(data.get("expires_at"))
    if expires is None or not now < expires <= now + MAX_APPROVAL:
        return None
    item = data.get("current")
    if not isinstance(item, dict) or not isinstance(item.get("item_id"), int):
        return None
    hosts = item.get("allowed_hosts")
    if not isinstance(hosts, list) or not hosts or not all(isinstance(h, str) and h for h in hosts):
        return None
    return item


def board_job(url: str) -> tuple[str, str] | None:
    """("linkedin" | "naukri", job id) when ``url`` is one LinkedIn or Naukri job's page."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https"):
        return None
    if host_matches(host, ("linkedin.com",)):
        match = LINKEDIN_VIEW_RE.match(parts.path)
        if match:
            return "linkedin", match.group(1)
        ids = parse_qs(parts.query).get("currentJobId") or []
        if LINKEDIN_JOBS_RE.match(parts.path) and len(ids) == 1 and ids[0].isdigit():
            return "linkedin", ids[0]
        return None
    if host_matches(host, ("naukri.com",)):
        match = NAUKRI_JOB_RE.match(parts.path)
        return ("naukri", match.group(1)) if match else None
    return None


def page_record(env: Mapping[str, str], item: dict, now: datetime | None = None) -> dict:
    """The page recorded for this start of ``item`` within the last 5 minutes, or {}."""
    data = _read_json(state_dir(env) / PAGE_FILE)
    if not isinstance(data, dict) or data.get("item_id") != item.get("item_id"):
        return {}
    if data.get("started_at") != item.get("started_at"):
        return {}
    stamp = _parse_time(data.get("ts"))
    now = now or datetime.now(timezone.utc)
    if stamp is None or not now - PAGE_TTL <= stamp <= now + timedelta(seconds=5):
        return {}
    return data


def page_host(env: Mapping[str, str], item: dict, now: datetime | None = None) -> str:
    """The page host recorded for this start of ``item`` within the last 5 minutes, or ""."""
    host = page_record(env, item, now).get("host")
    return host if isinstance(host, str) else ""


def _first_text(tool_response: Any) -> str:
    """The first text block of a tool reply (string, MCP content list or {"content": [...]})."""
    if isinstance(tool_response, str):
        return tool_response
    if isinstance(tool_response, Mapping):
        if isinstance(tool_response.get("text"), str):
            return tool_response["text"]
        tool_response = tool_response.get("content")
    if isinstance(tool_response, list):
        for block in tool_response:
            if isinstance(block, Mapping) and isinstance(block.get("text"), str):
                return block["text"]
            if isinstance(block, str):
                return block
    return ""


def page_url_from_response(tool_response: Any) -> str:
    """The URL on the reply's own "- Page URL:" header line, before any page snapshot."""
    text = _first_text(tool_response)
    end = HEADER_END_RE.search(text)
    header = text[:end.start()] if end else text
    match = PAGE_URL_LINE_RE.search(header)
    return match.group(1) if match else ""


def record_page(tool: str, tool_response: Any, env: Mapping[str, str]) -> bool:
    """Remember (or clear) the page host for the current item; True when written."""
    item = current_item(env)
    if item is None:
        return False
    url = page_url_from_response(tool_response) if tool in PAGE_STATE_TOOLS else ""
    host = host_of(url)
    found = board_job(url) if host else None
    record = {"item_id": item["item_id"], "started_at": item.get("started_at"), "host": host,
              "board_job": list(found) if found else None, "ts": datetime.now(timezone.utc).isoformat()}
    return _write_json(state_dir(env) / PAGE_FILE, record)


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _same_resume(path: Any, item: dict) -> bool:
    expected = item.get("resume_path")
    if not isinstance(path, str) or not isinstance(expected, str) or not path.strip() or not expected:
        return False
    if not os.path.isabs(path):
        return False
    real = os.path.normcase(os.path.realpath(path))
    if real != os.path.normcase(os.path.realpath(expected)):
        return False
    pinned = item.get("resume_sha256")
    return isinstance(pinned, str) and bool(pinned) and _sha256(real) == pinned


def flow_label(label: str, labels: frozenset = FLOW_LABELS) -> bool:
    """True when ``label`` (normalised) is exactly one of ``labels`` (the submit-flow labels)."""
    text = LABEL_SUFFIX_RE.sub("", re.sub(r"\s+", " ", str(label or "")).strip())
    return text in labels


def _kind_ok(kind: str, details: Mapping[str, Any], tool_input: Mapping[str, Any], item: dict,
             host: str) -> bool:
    if kind == KIND_SUBMIT_CLICK:
        label = str(details.get("label") or "")
        return flow_label(label) or (is_job_board(host) and flow_label(label, BOARD_FLOW_LABELS))
    if kind == KIND_CHOICE_FIELD:
        labels = details.get("labels")
        return (isinstance(labels, list) and bool(labels)
                and all(isinstance(t, str) and t and not CHOICE_NEVER.search(t) for t in labels))
    if kind == KIND_UPLOAD:
        files = tool_input.get("paths")
        return isinstance(files, list) and len(files) == 1 and _same_resume(files[0], item)
    if kind == KIND_KEY_COMBO:  # the autofill extension is for company portals only
        key = re.sub(r"\s+", "", str(tool_input.get("key") or "")).lower()
        return key in EXTENSION_SHORTCUTS and not is_job_board(host)
    return False


def _on_items_board_job(page: Mapping[str, Any], item: Mapping[str, Any], host: str) -> bool:
    """A job-board page counts only if it is exactly the item's own LinkedIn or Naukri job."""
    wanted = item.get("board_job")
    if not host_matches(host, AUTOPILOT_BOARDS) or not isinstance(wanted, Mapping):
        return False
    if host != BOARD_MAIN_HOSTS.get(str(wanted.get("board"))):
        return False
    return page.get("board_job") == [wanted.get("board"), wanted.get("id")]


def permits(kind: str, details: Mapping[str, Any], tool_input: Mapping[str, Any],
            env: Mapping[str, str], now: datetime | None = None) -> bool:
    """True when an approved Autopilot item lets this guard prompt be skipped."""
    if not kind or not autopilot_on(env):
        return False
    item = current_item(env, now)
    if item is None:
        return False
    page = page_record(env, item, now)
    host = page.get("host") if isinstance(page.get("host"), str) else ""
    if not host or not host_matches(host, item["allowed_hosts"]):
        return False
    if is_job_board(host) and not _on_items_board_job(page, item, host):
        return False
    return _kind_ok(kind, details, tool_input if isinstance(tool_input, Mapping) else {}, item, host)
