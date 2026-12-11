"""profile/checklist.py and its sync with references/rubrics/profile-checklists.md."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from jobpilot.profile import checklist

REPO = Path(__file__).resolve().parent.parent
CHECKLIST_DOC = REPO / "references" / "rubrics" / "profile-checklists.md"
RUBRIC_DOC = REPO / "references" / "rubrics" / "resume-100.md"
TODAY = date(2026, 12, 1)


def _row(key, value, provenance="resume_extracted", updated="2026-11-20T00:00:00Z") -> dict:
    return {"key": key, "value": value, "provenance": provenance, "updated_at": updated}


def test_doc_lists_every_required_fact():
    doc = CHECKLIST_DOC.read_text(encoding="utf-8").replace("\\|", "|")
    for item in checklist.REQUIRED_FACTS:
        assert f"`{item['need']}`" in doc, item["need"]
        assert item["items"] in doc


def test_doc_has_all_checklist_items():
    doc = CHECKLIST_DOC.read_text(encoding="utf-8")
    for prefix, count in (("N", 13), ("L", 12)):
        for number in range(1, count + 1):
            assert re.search(rf"^\| {prefix}{number} \|", doc, re.M), f"{prefix}{number}"


def test_rubric_lists_every_check_id():
    doc = RUBRIC_DOC.read_text(encoding="utf-8")
    for check_id in ("A1", "A2", "A3", "A4", "A5", "B1", "B2", "B3", "B4", "C1", "C2", "C3", "D1", "D2",
                     "D3", "D4", "D5", "E1", "E2", "E3", "F1", "G1", "G2", "G3", "H1", "H2"):
        assert f"| {check_id} |" in doc, check_id
    for role in ("Frontend", "Backend", "Full-stack", "Data analyst", "Data scientist", "DevOps", "QA",
                 "Mobile"):
        assert f"| {role}" in doc, role


def test_missing_needs_any_of_and_counts():
    facts = {"experience.latest_title": "x", **{f"skills.s{i}": {} for i in range(4)}}
    needs = {item["need"] for item in checklist.missing_facts(facts)}
    assert "experience.current_title|experience.latest_title" not in needs
    assert "skills.*>=5" in needs
    facts["skills.s5"] = {}
    assert "skills.*>=5" not in {item["need"] for item in checklist.missing_facts(facts)}


def test_region_specific_rows():
    global_needs = {item["need"] for item in checklist.missing_facts({}, "global")}
    india_needs = {item["need"] for item in checklist.missing_facts({}, "india")}
    assert "compensation.current_ctc_lpa" not in global_needs
    assert "compensation.current_ctc_lpa" in india_needs


def test_conflicts_with_resume_and_internal():
    rows = [_row("contact.email", "old@example.com", "user_confirmed"),
            _row("contact.phone", "+91 90000 11111", "user_confirmed"),
            _row("experience.total_months", 24), _row("experience.relevant_months", 30),
            _row("experience.current_company", "Gone Ltd"),
            _row("experience.entries", [{"company": "Lumen Ledger Labs"}])]
    resume = (REPO / "tests" / "fixtures" / "resume_basic.md").read_text(encoding="utf-8")
    report = checklist.audit(rows, resume_text=resume, region="global", today=TODAY)
    keys = {c["key"] for c in report["conflicts"]}
    assert keys == {"contact.email", "experience.relevant_months", "experience.current_company"}


def test_stale_facts():
    rows = [_row("compensation.current_ctc_lpa", 10, updated="2026-06-01T00:00:00Z"),
            _row("identity.name", "A B", updated="2026-06-01T00:00:00Z"),
            _row("contact.email", "a@example.com", updated="2025-01-01T00:00:00Z"),
            _row("experience.total_months", 50)]
    resume = (REPO / "tests" / "fixtures" / "resume_basic.md").read_text(encoding="utf-8")
    stale = {s["key"] for s in checklist.audit(rows, resume_text=resume, region="global",
                                                today=TODAY)["stale"]}
    assert stale == {"compensation.current_ctc_lpa", "contact.email", "experience.total_months"}


def test_audit_counts_ai_inferred_and_provenance():
    rows = [_row("skills.go", {}, "ai_inferred"), _row("skills.rust", {}, "ai_inferred"),
            _row("identity.name", "A B", "user_confirmed", updated="bad-date")]
    report = checklist.audit(rows, resume_text=None, region="global", today=TODAY)
    assert report["ai_inferred"] == {"count": 2, "keys": ["skills.go", "skills.rust"]}
    assert report["by_provenance"] == {"ai_inferred": 2, "user_confirmed": 1}
    assert report["stale"] == []
