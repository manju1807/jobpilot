"""Guard hardening: Unicode tricks (H1), input tools (M1), navigation (M2), other MCPs (H3)."""

from __future__ import annotations

import io
import json

import pytest

from jobwise.security import guard

JP = "mcp__plugin_jobwise_jobwise-browser__"


def decide_json(tool_name: str, **tool_input) -> dict:
    out = io.StringIO()
    raw = json.dumps({"tool_name": tool_name, "tool_input": tool_input})
    # Scope "all": these tests check the rules themselves, for every browser server.
    assert guard.main(stdin=io.StringIO(raw), stdout=out, env={"JOBWISE_GUARD_SCOPE": "all"}) == 0
    return json.loads(out.getvalue())


def asks(tool_name: str, fragment: str = "", **tool_input) -> str:
    decoded = decide_json(tool_name, **tool_input)
    assert decoded, f"expected ask for {tool_name} {tool_input}"
    output = decoded["hookSpecificOutput"]
    assert output["permissionDecision"] == "ask"
    reason = output["permissionDecisionReason"]
    assert fragment.lower() in reason.lower(), reason
    return reason


def allows(tool_name: str, **tool_input) -> None:
    assert decide_json(tool_name, **tool_input) == {}


# ------------------------------------------------------------------ H1: normalisation


def test_normalise_folds_fullwidth_zero_width_case_and_accents():
    assert guard.normalise("Ａｐｐｌｙ") == ("apply", False)
    assert guard.normalise("App\u200bly\u2060") == ("apply", True)
    assert guard.normalise("  BESTÄTIGEN \n jetzt ") == ("bestatigen jetzt", False)


@pytest.mark.parametrize("label", [
    "App\u200bly", "Sub\u200cmit", "S\u00adend", "\ufeffConfirm", "Sh\u2060ow more", "Next\u200d",
])
def test_zero_width_and_format_characters_ask(label):
    asks(JP + "browser_click", "hidden", element=label, target="e1")


@pytest.mark.parametrize("label", [
    "\u0410\u0440\u0440ly",          # Cyrillic A, er, er + Latin ly
    "Subm\u0456t",                    # Cyrillic i
    "C\u043enfirm",                   # Cyrillic o
    "\u0391pply",                     # Greek Alpha
])
def test_cyrillic_and_greek_look_alikes_ask(label):
    asks(JP + "browser_click", "another script", element=label, target="e1")


def test_fully_cyrillic_label_asks():
    asks(JP + "browser_click", "no latin letters", element="\u041e\u0442\u043f\u0440\u0430\u0432\u0438\u0442\u044c")


@pytest.mark.parametrize("label", ["Ａｐｐｌｙ", "ＳＵＢＭＩＴ", "Ｓｅｎｄ ｎｏｗ"])
def test_fullwidth_labels_ask(label):
    asks(JP + "browser_click", "matched", element=label, target="e1")


@pytest.mark.parametrize("label", ["आवेदन करें", "जमा करें", "✓", "→", "12"])
def test_labels_without_latin_letters_ask(label):
    asks(JP + "browser_click", "no latin letters", element=label, target="e1")


@pytest.mark.parametrize("label", ["Bewerbung absenden", "Jetzt bewerben", "Bestätigen", "Weiter",
                                   "Postuler", "Enviar solicitud", "Envoyer"])
def test_german_french_spanish_submit_labels_ask(label):
    asks(JP + "browser_click", "matched", element=label, target="e1")


@pytest.mark.parametrize("label", [
    "Register", "Sign up", "Signup", "Sign-up", "Enrol", "Enroll now", "Complete", "Place order",
    "Request referral", "Post", "Publish", "Share", "Send", "I'm interested", "Im interested",
    "Interested", "Yes", "OK", "Verify", "Withdraw application", "Connect", "Invite", "Message",
    "Follow", "Easy Apply", "Quick apply", "1-click apply", "One click",
])
def test_extended_submit_words_ask(label):
    asks(JP + "browser_click", "matched", element=label, target="e1")


@pytest.mark.parametrize("label", ["Book a demo", "Posted 3 days ago", "Token details", "Show more",
                                   "Salary filter", "Close banner"])
def test_short_words_match_whole_words_only(label):
    allows(JP + "browser_click", element=label, target="e1")


def test_accented_latin_label_is_still_readable():
    allows(JP + "browser_click", element="Détails du poste", target="e1")


def test_opaque_ref_still_asks():
    asks(JP + "browser_click", "no readable", ref="e42")


# ---------------------------------------------------------------------- M1: inputs


@pytest.mark.parametrize("text", ["line one\nline two", "a\rb", "done\r\n"])
def test_type_with_line_break_asks(text):
    asks(JP + "browser_type", "line break", element="Cover note", target="e3", text=text)


@pytest.mark.parametrize("submit", [True, 1, "yes"])
def test_type_with_truthy_submit_asks(submit):
    asks(JP + "browser_type", "submit", element="Search", target="e3", text="react", submit=submit)


def denies(tool_name: str, fragment: str = "", **tool_input) -> str:
    decoded = decide_json(tool_name, **tool_input)
    assert decoded, f"expected deny for {tool_name} {tool_input}"
    output = decoded["hookSpecificOutput"]
    assert output["permissionDecision"] == "deny"
    reason = output["permissionDecisionReason"]
    assert fragment.lower() in reason.lower(), reason
    return reason


SECRET_FIELD_LABELS = ["Password", "Passcode", "OTP", "One-time code", "PIN", "CVV", "CVC", "Card number",
                       "Enter your password", "Security code", "Verification code", "Pass\u200bword",
                       "ＰＡＳＳＷＯＲＤ"]


@pytest.mark.parametrize("label", SECRET_FIELD_LABELS)
def test_password_otp_pin_and_card_fields_are_denied_for_every_input_tool(label):
    reason = denies(JP + "browser_type", "type it yourself", element=label, target="e1", text="x")
    assert "Jobwise never types these" in reason
    denies(JP + "browser_type", "type it yourself", element=label, target="e1", text="x", submit=True)
    denies(JP + "browser_select_option", "type it yourself", element=label, target="e1", values=["x"])
    denies(JP + "browser_fill_form", "type it yourself",
           fields=[{"name": label, "type": "textbox", "ref": "e1", "value": "x"}])
    denies("mcp__chrome-devtools__fill", "type it yourself", element=label, uid="e1", value="x")


def test_fill_form_denies_password_type_and_wins_over_earlier_ask():
    denies(JP + "browser_fill_form", "type it yourself",
           fields=[{"name": "Login", "type": "password", "ref": "e1", "value": "x"}])
    denies(JP + "browser_fill_form", "type it yourself", fields=[
        {"name": "I agree to the terms", "type": "checkbox", "ref": "e1", "value": "true"},
        {"name": "Password", "type": "textbox", "ref": "e2", "value": "x"},
    ])


@pytest.mark.parametrize("label", ["SSN", "Aadhaar number", "PAN"])
def test_id_fields_ask_for_every_input_tool(label):
    reason = asks(JP + "browser_type", "the user must type this", element=label, target="e1", text="x")
    assert "credential or ID field" in reason
    asks(JP + "browser_select_option", "credential", element=label, target="e1", values=["x"])
    asks(JP + "browser_fill_form", "credential",
         fields=[{"name": label, "type": "textbox", "ref": "e1", "value": "x"}])


def test_decision_denies_property():
    decision = guard.decide(JP + "browser_type", {"element": "Password", "target": "e1", "text": "x"})
    assert decision.denies and not decision.asks and decision.category == guard.INPUT


@pytest.mark.parametrize("label", ["Shipping address", "Opinion", "Japan office", "Expand panel"])
def test_credential_words_need_whole_words(label):
    allows(JP + "browser_type", element=label, target="e1", text="x")


def test_fill_form_plain_text_fields_allowed():
    allows(JP + "browser_fill_form", fields=[
        {"name": "Full name", "type": "textbox", "ref": "e1", "value": "Asha Example"},
        {"name": "Notice period", "type": "combobox", "ref": "e2", "value": "30 days"},
    ])


@pytest.mark.parametrize("field, fragment", [
    ({"name": "I agree to the terms", "type": "textbox"}, "consent"),
    ({"name": "Share my profile with partners", "type": "textbox"}, "consent"),
    ({"name": "Subscribe to job alerts", "type": "textbox"}, "consent"),
    ({"name": "Consent", "type": "textbox"}, "consent"),
    ({"name": "Submit", "type": "button"}, "submit"),
    ({"name": "Relocate?", "type": "checkbox"}, "checkbox"),
    ({"name": "Work mode", "type": "radio"}, "radio"),
    ({"type": "textbox", "ref": "e9"}, "no name"),
    ({"name": "Na\u200bme", "type": "textbox"}, "hidden"),
])
def test_fill_form_risky_fields_ask(field, fragment):
    asks(JP + "browser_fill_form", fragment, fields=[{"name": "Full name", "type": "textbox"}, field])


@pytest.mark.parametrize("tool_input", [{}, {"fields": []}, {"fields": "x"}])
def test_fill_form_without_fields_asks(tool_input):
    asks(JP + "browser_fill_form", "no readable list", **tool_input)


@pytest.mark.parametrize("tool_input", [{"ref": "e4", "values": ["Yes"]}, {"element": "", "values": ["1"]}])
def test_select_without_readable_description_asks(tool_input):
    asks(JP + "browser_select_option", "no readable description", **tool_input)


def test_select_with_hidden_characters_asks():
    asks(JP + "browser_select_option", "hidden", element="Notice\u200b period", values=["30"])


# -------------------------------------------------------------------- M2: navigate


@pytest.mark.parametrize("url", [
    "https://jobs.example.test/123/apply",
    "https://jobs.example.test/123?step=submit",
    "https://jobs.example.test/confirm",
    "https://jobs.example.test/#/apply",
    "https://jobs.example.test/x?action=Ａｐｐｌｙ",
    "https://jobs.example.test/a%70ply",
])
def test_navigate_to_submit_like_paths_asks(url):
    asks(JP + "browser_navigate", "submit or apply", url=url)


def test_navigate_with_long_query_asks():
    asks(JP + "browser_navigate", "query string", url="https://collector.example.test/p?d=" + "x" * 201)


@pytest.mark.parametrize("url", ["file:///C:/Users/me/.ssh/id_rsa", "javascript:alert(1)",
                                 "data:text/html,hi", "chrome://settings", "jobs.example.test/1"])
def test_navigate_to_non_web_schemes_asks(url):
    asks(JP + "browser_navigate", "not an http or https page", url=url)


@pytest.mark.parametrize("url", ["https://jobs.example.test/1", "https://apply.workable.com/examplecorp/j/ABC123/",
                                 "about:blank", "https://www.example.test/search?q=react&page=2"])
def test_ordinary_navigation_allowed(url):
    allows(JP + "browser_navigate", url=url)


def test_navigate_without_url_asks():
    asks(JP + "browser_navigate", "no URL")


def test_navigate_audit_detail_drops_query_and_credentials():
    decision = guard.decide(JP + "browser_navigate",
                            {"url": "https://user:pw@jobs.example.test/view/1?token=abc#frag"})
    assert decision.category == guard.NAVIGATE
    assert decision.details == {"url": "https://jobs.example.test/view/1"}


# -------------------------------------------------- H3: other browser MCPs and mail


@pytest.mark.parametrize("tool_name", [
    "mcp__plugin_playwright_playwright__browser_click", "mcp__playwright__browser_click",
    "mcp__chrome-devtools__click", "mcp__plugin_ecc_chrome-devtools__click",
    "mcp__puppeteer__puppeteer_click",
])
def test_same_click_rules_for_every_browser_server(tool_name):
    asks(tool_name, "matched", element="Submit application", uid="1_2", selector="#go")
    allows(tool_name, element="Show more", uid="1_3")


@pytest.mark.parametrize("tool_name, tool_input", [
    ("mcp__chrome-devtools__navigate_page", {"url": "https://jobs.example.test/1/apply"}),
    ("mcp__chrome-devtools__new_page", {"url": "file:///etc/passwd"}),
    ("mcp__chrome-devtools__fill", {"uid": "1_4", "value": "line\nbreak"}),
    ("mcp__chrome-devtools__type_text", {"text": "x", "submitKey": "Enter"}),
    ("mcp__chrome-devtools__press_key", {"key": "Enter"}),
    ("mcp__chrome-devtools__upload_file", {"uid": "1_5", "filePath": "cv.pdf"}),
    ("mcp__chrome-devtools__evaluate_script", {"function": "() => 1"}),
    ("mcp__chrome-devtools__fill_form", {"elements": [{"uid": "1_6", "value": "x"}]}),
    ("mcp__claude-in-chrome__computer", {"action": "left_click", "coordinate": [10, 20]}),
    ("mcp__claude-in-chrome__computer", {"action": "key", "text": "Return"}),
    ("mcp__claude-in-chrome__form_input", {"ref": "ref_3", "value": True}),
    ("mcp__claude-in-chrome__javascript_tool", {"text": "document.forms[0].submit()"}),
    ("mcp__Claude_Browser__browser_batch", {"actions": []}),
    ("mcp__puppeteer__puppeteer_evaluate", {"script": "1"}),
])
def test_other_browser_servers_ask_for_risky_actions(tool_name, tool_input):
    asks(tool_name, "", **tool_input)


@pytest.mark.parametrize("tool_name, tool_input", [
    ("mcp__chrome-devtools__take_snapshot", {}),
    ("mcp__chrome-devtools__navigate_page", {"type": "back"}),
    ("mcp__claude-in-chrome__read_page", {}),
    ("mcp__claude-in-chrome__computer", {"action": "screenshot"}),
    ("mcp__claude-in-chrome__computer", {"action": "key", "text": "Tab"}),
    ("mcp__Claude_Browser__navigate", {"url": "https://jobs.example.test/1"}),
    ("mcp__puppeteer__puppeteer_screenshot", {"name": "x"}),
])
def test_other_browser_servers_allow_safe_actions(tool_name, tool_input):
    allows(tool_name, **tool_input)


@pytest.mark.parametrize("tool_name", [
    "mcp__gmail__send_message", "mcp__plugin_x_gmail__send_email", "mcp__Gmail__send_draft",
    "mcp__google-workspace__reply", "mcp__google_workspace__forward", "mcp__googleworkspace__gmail_send_message",
    "mcp__f3c9edec-5d82-45e0-a8d2-a3c2c51f7078__send_message",
    "mcp__f3c9edec-5d82-45e0-a8d2-a3c2c51f7078__reply_all", "mcp__google_workspace__send_gmail_message",
])
def test_mail_send_tools_ask(tool_name):
    asks(tool_name, "sends an email", to="hr@example.test", body="hi")


@pytest.mark.parametrize("tool_name", [
    "mcp__gmail__create_draft", "mcp__gmail__search_threads", "mcp__slack__slack_send_message",
    "mcp__f3c9edec-5d82-45e0-a8d2-a3c2c51f7078__get_thread",
])
def test_mail_guard_ignores_non_send_tools(tool_name):
    assert not guard.is_mail_send(tool_name)
