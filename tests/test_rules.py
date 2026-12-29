"""Approval and counting rules, without model calls."""

import asyncio
import json

import pytest

import agent


@pytest.fixture
def add_mail(tmp_path, monkeypatch):
    """Use temporary files and return a function that adds a mail."""
    mails = []
    (tmp_path / "tickets").mkdir()
    monkeypatch.setattr(agent, "LOG_PATH", str(tmp_path / "log.json"))
    monkeypatch.setattr(agent, "MAILS_PATH", str(tmp_path / "mails.json"))
    monkeypatch.setattr(agent, "TICKETS_PATH", str(tmp_path / "tickets"))

    def add(mail_id, sender="monitoring@kunde-a.example"):
        minute = int(mail_id[1:])
        mails.append({"mailId": mail_id, "received": f"2027-01-11T08:{minute:02}:00+01:00",
                      "mailSender": sender, "mailSubject": "Subject", "body": "Body"})
        (tmp_path / "mails.json").write_text(json.dumps(mails), encoding="utf-8")
        return mail_id

    return add


def ignore(mail_id, mail_type="alert", ci="SRV-DB01", event="disk", affected_object="C:"):
    """Return True if the mail was ignored without approval."""
    result = asyncio.run(agent.ignore_mail.func(mail_id, mail_type, ci, event, affected_object, "Reason"))
    return not result.startswith("NOT ignored")


def log():
    return agent.log_functions.read_log(agent.LOG_PATH)


def test_third_ignore_needs_approval_and_is_not_logged(add_mail):
    assert ignore(add_mail("M1"))
    assert ignore(add_mail("M2"), ci="srv-db01", affected_object="c")  # same alert, other spelling
    assert not ignore(add_mail("M3"))
    assert [(e["mailId"], e["approval"]) for e in log()] == [("M1", "None"), ("M2", "None")]


def test_recovery_restarts_count(add_mail):
    ignore(add_mail("M1"))
    ignore(add_mail("M2"))
    assert ignore(add_mail("M3"), mail_type="recovery")
    assert ignore(add_mail("M4"))
    assert ignore(add_mail("M5"))
    assert not ignore(add_mail("M6"))


def test_approved_ignore_restarts_count(add_mail):
    ignore(add_mail("M1"))
    ignore(add_mail("M2"))
    agent.ignore_repeated_mail.func(add_mail("M3"), "alert", "SRV-DB01", "disk", "C:", "Reason")
    assert log()[-1]["approval"] == "Yes"
    assert ignore(add_mail("M4"))
    assert ignore(add_mail("M5"))
    assert not ignore(add_mail("M6"))


def test_different_alerts_are_counted_separately(add_mail):
    ignore(add_mail("M1"))
    ignore(add_mail("M2"))
    assert ignore(add_mail("M3"), affected_object="D:")
    assert ignore(add_mail("M4"), ci="SRV-DB02")
    assert ignore(add_mail("M5"), event="cpu")
    assert ignore(add_mail("M6", sender="monitoring@kunde-b.example"))
    assert not ignore(add_mail("M7"))


def test_processing_order_does_not_bypass_the_rule(add_mail):
    for mail_id in ("M1", "M2", "M3"):
        add_mail(mail_id)
    assert ignore("M3")
    assert ignore("M1")
    assert not ignore("M2")


def test_info_mails_are_counted_too(add_mail):
    assert ignore(add_mail("M1"), mail_type="info")
    assert ignore(add_mail("M2"), mail_type="alert")  # another type does not avoid the count
    assert not ignore(add_mail("M3"), mail_type="info")


def test_get_tickets_returns_created_ticket(add_mail):
    assert agent.get_tickets.func() == []
    ticket = agent.create_ticket.func(add_mail("M1"), "A", "SRV-DB01", "Title", "Text", "high", "Reason")
    assert agent.get_tickets.func() == [ticket]


def test_processed_mail_cannot_be_processed_again(add_mail):
    ignore(add_mail("M1"))
    with pytest.raises(ValueError):
        ignore("M1")
    assert agent.get_new_mails.func() == []


def test_approval_modes():
    assert agent.create_ticket.approval_mode == "always_require"
    assert agent.ignore_repeated_mail.approval_mode == "always_require"
    assert agent.ignore_mail.approval_mode == "never_require"


@pytest.mark.parametrize("tool_name, action", agent.ACTIONS.items())
def test_rejection_is_logged_and_nothing_is_executed(add_mail, tmp_path, tool_name, action):
    call = agent.Content.from_function_call(
        "call-1", tool_name, arguments={"mail_id": add_mail("M1"), "justification": "Reason"}
    )
    request = agent.Content.from_function_approval_request("request-1", call)
    assert agent.answer_approval(request, approved=False).approved is False
    assert [(e["action"], e["approval"]) for e in log()] == [(action, "Rejected")]
    assert list((tmp_path / "tickets").iterdir()) == []
