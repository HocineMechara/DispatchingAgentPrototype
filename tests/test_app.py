"""User interface with a fake agent, without model calls."""

import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import agent

APP = str(Path(__file__).parent.parent / "app.py")


class FakeAgent:
    """Asks for two tickets on the first run and answers "Done" afterwards."""

    def __init__(self):
        self.inputs = []

    def create_session(self):
        return object()

    async def run(self, agent_input, session):
        self.inputs.append(agent_input)
        if len(self.inputs) > 1:
            return SimpleNamespace(text="Done", user_input_requests=[])
        requests = []
        for mail_id in ("M1", "M2"):
            arguments = {"mail_id": mail_id, "title": "Title", "justification": "Reason"}
            call = agent.Content.from_function_call(f"call-{mail_id}", "create_ticket", arguments=arguments)
            requests.append(agent.Content.from_function_approval_request(mail_id, call))
        return SimpleNamespace(text="", user_input_requests=requests)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    fake_agent = FakeAgent()
    monkeypatch.setattr(agent, "create_agent", lambda: fake_agent)
    monkeypatch.setattr(agent, "LOG_PATH", str(tmp_path / "log.json"))
    monkeypatch.setattr(agent, "MAILS_PATH", str(tmp_path / "mails.json"))
    mails = [{"mailId": m, "received": "2027-01-11T08:00:00+01:00", "mailSender": "a@b.example",
              "mailSubject": "Subject", "body": "Body"} for m in ("M1", "M2")]
    (tmp_path / "mails.json").write_text(json.dumps(mails), encoding="utf-8")
    return fake_agent


@pytest.fixture
def manual_app(fake, monkeypatch):
    """App with Auto Run switched off before the first mailbox check."""
    monkeypatch.setattr(agent, "MAILS_PATH", agent.MAILS_PATH + ".empty")
    Path(agent.MAILS_PATH).write_text("[]", encoding="utf-8")
    app = AppTest.from_file(APP).run()
    app.toggle[0].set_value(False).run()
    monkeypatch.setattr(agent, "MAILS_PATH", agent.MAILS_PATH.removesuffix(".empty"))
    return app


def test_agent_continues_only_after_all_decisions(fake, manual_app):
    app = manual_app
    assert not app.exception and fake.inputs == []

    app.chat_input[0].set_value("Process the new emails").run()
    assert fake.inputs == ["Process the new emails"]
    assert app.chat_input[0].disabled

    app.button(key="approve_M1").click().run()
    assert len(fake.inputs) == 1  # M2 is still open

    app.button(key="reject_M2").click().run()
    assert [c.approved for c in fake.inputs[1].contents] == [True, False]
    assert not app.chat_input[0].disabled and not app.exception
    assert [(e["mailId"], e["approval"]) for e in agent.log_functions.read_log(agent.LOG_PATH)] == [("M2", "Rejected")]


def test_auto_run_waits_for_approvals_and_interval(fake):
    app = AppTest.from_file(APP).run()
    assert app.toggle[0].value is True and app.number_input[0].value == 15
    assert len(fake.inputs) == 1 and "M1, M2" in fake.inputs[0]

    chat = app.session_state.chat
    chat.last_check -= timedelta(hours=1)
    app.run()
    assert len(fake.inputs) == 1  # approvals are pending

    app.button(key="approve_M1").click().run()
    app.button(key="approve_M2").click().run()
    assert len(fake.inputs) == 2  # the decisions; the mails were already seen, so no further model call
    checked = chat.last_check
    app.run()
    assert chat.last_check == checked  # not due yet
    chat.last_check -= timedelta(minutes=16)
    app.run()
    assert chat.last_check > checked and len(fake.inputs) == 2
    assert not app.exception


def test_failed_run_is_shown(fake, manual_app, monkeypatch):
    async def fail(agent_input, session):
        raise RuntimeError("no connection")

    monkeypatch.setattr(fake, "run", fail)
    app = manual_app
    app.chat_input[0].set_value("Hello").run()
    assert "no connection" in app.error[0].value and not app.exception
