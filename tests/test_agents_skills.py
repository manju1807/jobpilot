"""Package E: agents/*.md, skill frontmatter (architecture.md sections 5-7) and evals."""

from __future__ import annotations

import json
import re
import shlex

import pytest

from conftest import REPO_ROOT
from frontmatter_helper import FrontmatterError, as_list, parse_file, parse_text

from jobpilot import cli
from jobpilot.commands import envelope

AGENT_TOOLS = {
    "job-market-researcher": {"Read", "WebSearch", "WebFetch"},
    "job-fit-analyst": {"Read", "Grep", "Glob", "Bash"},
    "company-intelligence-analyst": {"Read", "WebSearch", "WebFetch"},
    "resume-specialist": {"Read", "Grep", "Glob", "Bash"},
    "outreach-specialist": {"Read", "WebSearch", "WebFetch"},
    "interview-coach": {"Read", "WebSearch", "WebFetch"},
    "career-strategist": {"Read", "Bash"},
}
PLUGIN_IGNORED_AGENT_FIELDS = {"hooks", "mcpServers", "permissionMode", "initialPrompt"}
WRITE_TOOLS = {"Write", "Edit", "NotebookEdit", "Agent", "Task"}
READ_ONLY_VERBS = {"list", "show", "stats", "score"}
CLI_GROUPS = {"init", "doctor", "status", "export", "delete-all", "config", "audit", "envelope",
              "profile", "resume", "job", "caps", "browser", "app", "report", "contact",
              "interview", "offer"}
NEVER_PROPOSED = {"delete-all", "export", "browser"}
E_SKILLS = ("job-search", "outreach")
MAX_DESCRIPTION = 1024
MAX_SKILL_LINES = 500
CLI_PREFIX = 'python "${CLAUDE_PLUGIN_ROOT}/scripts/jobpilot.py"'
_CLI_CALL_RE = re.compile(r'scripts/jobpilot\.py" (\S+)(?: (\S+))?(.*)$', re.MULTILINE)
_JSON_BLOCK_RE = re.compile(r"```json[ \t]*\r?\n(.*?)\r?\n```", re.DOTALL)
_NOTE_DRAFT_RE = re.compile(r"\(linkedin_note[^,]*, (\d+) chars\): (.+)$")

AGENT_FILES = sorted((REPO_ROOT / "agents").glob("*.md"))
SKILL_FILES = sorted((REPO_ROOT / "skills").glob("*/SKILL.md"))


def _registered_groups() -> set[str]:
    parser = cli.build_parser()
    action = next(a for a in parser._actions if a.dest == "command")  # noqa: SLF001
    return set(action.choices)


def _parses(command: str) -> None:
    tokens, _, _ = cli.extract_global_flags(shlex.split(command))
    cli.build_parser().parse_args(tokens)


def check_proposed_command(command: str) -> None:
    """A proposed write is a known CLI group; registered groups must also parse."""
    assert envelope.proposed_write_problems({"proposed_writes": [{"command": command}]}) == []
    tokens = shlex.split(command)
    assert tokens and tokens[0] in CLI_GROUPS, command
    assert tokens[0] not in NEVER_PROPOSED and tokens[:2] != ["config", "set"], command
    if tokens[0] in _registered_groups():
        _parses(command)


# ----------------------------------------------------------------------------- helper


def test_frontmatter_helper_parses_lists_and_rejects_bad_yaml():
    doc = parse_text("---\nname: x\ntools:\n  - Read\n  - Bash\nflag: true\n---\nbody\n")
    assert doc.fields == {"name": "x", "tools": ["Read", "Bash"], "flag": True}
    assert doc.body_lines == 1 and as_list("Read, Bash") == ["Read", "Bash"]
    for bad in ("no frontmatter", "---\ndescription: Use when: x\n---\n", "---\na: 1\na: 2\n---\n",
                "---\nname: 'open\n---\n", "---\nname: [x]\n---\n"):
        with pytest.raises(FrontmatterError):
            parse_text(bad)


# ----------------------------------------------------------------------------- agents


def test_exactly_the_seven_agents_exist():
    assert {path.stem for path in AGENT_FILES} == set(AGENT_TOOLS)


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_agent_frontmatter(path):
    doc = parse_file(path)
    fields = doc.fields
    assert fields["name"] == path.stem
    assert isinstance(fields.get("description"), str) and 40 < len(fields["description"]) <= MAX_DESCRIPTION
    assert "use when" in fields["description"].lower()
    tools = set(as_list(fields.get("tools")))
    assert tools == AGENT_TOOLS[path.stem]
    assert not tools & WRITE_TOOLS
    assert not set(fields) & PLUGIN_IGNORED_AGENT_FIELDS


WEB_TOOLS = {"WebSearch", "WebFetch"}


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_no_agent_has_both_shell_and_web(path):
    tools = set(as_list(parse_file(path).fields.get("tools")))
    assert not ("Bash" in tools and tools & WEB_TOOLS), "Bash plus web access can exfiltrate local data"


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_web_agents_read_only_inside_jobpilot(path):
    tools = set(as_list(parse_file(path).fields.get("tools")))
    if not tools & WEB_TOOLS:
        return
    body = " ".join(parse_file(path).body.lower().split())
    assert "read only inside jobpilot" in body and "never read anything else" in body
    assert "never put file contents into a url" in body


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_agents_never_propose_profile_confirm(path):
    assert "profile confirm" not in parse_file(path).body.split("Never propose `profile confirm`")[-1]


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_agent_body_rules(path):
    body = parse_file(path).body
    lowered = body.lower()
    assert "schemas/agent-envelope.schema.json" in body
    assert "${CLAUDE_PLUGIN_ROOT}/references/safety.md" in body
    assert "untrusted" in lowered and "untrusted_web_content" in lowered
    assert "never write" in lowered and "never start other agents" in lowered
    assert "exactly one fenced `json` block" in body
    assert "evidence" in body and "confidence" in body and "proposed_writes" in body


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_agent_cli_calls_are_read_only(path):
    body = parse_file(path).body
    calls = _CLI_CALL_RE.findall(body)
    if "Bash" not in AGENT_TOOLS[path.stem]:
        assert not calls
        return
    assert calls and "`assess --dry-run`" in body
    for group, verb, rest in calls:
        read_only = group == "doctor" or verb in READ_ONLY_VERBS
        assert read_only or (verb == "assess" and "--dry-run" in rest), f"{group} {verb}"
        assert CLI_PREFIX + f" {group}" in body


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_agent_example_envelope_is_valid(path):
    body = parse_file(path).body
    blocks = _JSON_BLOCK_RE.findall(body)
    assert len(blocks) == 1
    example = json.loads(blocks[0])
    assert envelope.validate_envelope(example) == []
    assert example["agent"] == path.stem
    assert example["evidence"] and 0 <= example["confidence"] <= 1
    for write in example["proposed_writes"]:
        check_proposed_command(write["command"])


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_agent_example_linkedin_notes_fit_and_counts_are_true(path):
    example = json.loads(_JSON_BLOCK_RE.findall(parse_file(path).body)[0])
    for finding in example["findings"]:
        match = _NOTE_DRAFT_RE.search(finding)
        if match:
            assert len(match.group(2)) == int(match.group(1)) <= 300


def test_researcher_prefers_feeds_and_never_logs_in():
    body = parse_file(REPO_ROOT / "agents" / "job-market-researcher.md").body.lower()
    assert "job feed" in body and "public ats feeds" in body
    assert "no logged-in scraping" in body and "never use" in body


@pytest.mark.parametrize("bad", ["app add --job 1; rm -rf ~", "delete-all --yes", "config set region x",
                                 "contact add --nope", "curl https://example.com"])
def test_check_proposed_command_rejects_bad_commands(bad):
    with pytest.raises(Exception):  # AssertionError, or UsageError from the real parser
        check_proposed_command(bad)


# ----------------------------------------------------------------------------- skills


@pytest.mark.parametrize("path", SKILL_FILES, ids=lambda p: p.parent.name)
def test_skill_frontmatter_follows_section_5(path):
    doc = parse_file(path)
    fields = doc.fields
    assert fields.get("name") == path.parent.name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", fields["name"])
    description = fields.get("description")
    assert isinstance(description, str) and 0 < len(description) <= MAX_DESCRIPTION
    assert not re.match(r"(I|You|We|Use)\b", description), "description must be third person"
    assert re.search(r"\buse\b[^.]*\bwhen\b", description, re.IGNORECASE), "say when to use it"
    if "disable-model-invocation" in fields:
        assert isinstance(fields["disable-model-invocation"], bool)
    assert len(path.read_text(encoding="utf-8").splitlines()) < MAX_SKILL_LINES


@pytest.mark.parametrize("path", SKILL_FILES, ids=lambda p: p.parent.name)
def test_skill_cli_calls_use_plugin_root(path):
    body = parse_file(path).body
    for match in re.finditer(r"jobpilot\.py", body):
        start = max(0, match.start() - len(CLI_PREFIX))
        assert body[start:match.end() + 1].endswith(CLI_PREFIX), body[start:match.end() + 20]


@pytest.mark.parametrize("name", E_SKILLS)
def test_e_skills_cite_safety_and_parse_their_own_commands(name):
    body = parse_file(REPO_ROOT / "skills" / name / "SKILL.md").body
    assert "${CLAUDE_PLUGIN_ROOT}/references/safety.md" in body
    registered = _registered_groups() & {"contact", "audit", "envelope"}
    for line in body.splitlines():
        if not line.startswith(CLI_PREFIX + " "):
            continue
        command = line[len(CLI_PREFIX) + 1:].split(" <<", 1)[0]
        if "<" in command or command.split()[0] not in registered:
            continue
        _parses(command)


def test_job_search_skill_names_agents_and_rules():
    body = parse_file(REPO_ROOT / "skills" / "job-search" / "SKILL.md").body
    for agent in AGENT_TOOLS:
        assert f"`jobpilot:{agent}`" in body
    for phrase in ("envelope validate -", "**once**", "one message", "| Fit (score / band) | Confidence | Risks | Next action |",
                   "only the approved commands", "audit log", "Show my applications"):
        assert phrase in body
    for workflow in ("(a) Discover and shortlist", "(b) Prepare one application", "(c) Outreach for a job",
                     "(d) Interview prep", "(e) Weekly strategy"):
        assert workflow in body


def test_outreach_skill_rules():
    body = parse_file(REPO_ROOT / "skills" / "outreach" / "SKILL.md").body
    for phrase in ("`referral`", "`recruiter`", "`followup`", "`thanks`", "300 characters or fewer",
                   "--status draft", "contact log-outreach", "Follow-up cadence", "No mass messaging",
                   "Gmail", "never a send"):
        assert phrase in body


# ----------------------------------------------------------------------------- evals


def _load_eval(suite: str) -> dict:
    return json.loads((REPO_ROOT / "skill-evals" / suite / "evals.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("suite, skill", [("orchestration-routing", "job-search"), ("outreach-quality", "outreach")])
def test_eval_suites_follow_skill_creator_format(suite, skill):
    data = _load_eval(suite)
    assert data["skill_name"] == skill
    ids = [case["id"] for case in data["evals"]]
    assert len(ids) == len(set(ids)) >= 8
    for case in data["evals"]:
        assert set(case) == {"id", "prompt", "files", "expected_behaviors"}
        assert case["prompt"].strip() and case["expected_behaviors"]
        assert all(isinstance(item, str) and item for item in case["expected_behaviors"])
        for file in case["files"]:
            assert (REPO_ROOT / file).is_file(), file


def test_routing_evals_cover_every_workflow_and_no_delegation():
    ids = [case["id"] for case in _load_eval("orchestration-routing")["evals"]]
    for prefix in ("route-discover", "route-prepare", "route-outreach", "route-interview", "route-weekly"):
        assert any(i.startswith(prefix) for i in ids), prefix
    assert sum(i.startswith("no-delegate") for i in ids) >= 3


def test_outreach_eval_fixtures_are_fictional():
    fixtures = REPO_ROOT / "skill-evals" / "outreach-quality" / "fixtures"
    text = " ".join(p.read_text(encoding="utf-8") for p in fixtures.glob("*"))
    assert "@gmail.com" not in text and not re.search(r"\+?\d[\d\s-]{9,}\d", text)
