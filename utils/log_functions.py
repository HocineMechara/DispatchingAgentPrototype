"""Read and write the decision log (append only)."""

import json
from datetime import datetime
from pathlib import Path
from typing import Literal, get_args

Action = Literal["Create Ticket", "Ignore"]
Approval = Literal["None", "Yes", "Rejected"]


def read_log(log_path: str) -> list[dict[str, str]]:
    """Return all log entries, oldest first. A missing or empty log returns an empty list."""
    path = Path(log_path)
    if not path.exists():
        return []
    content = path.read_text(encoding="utf-8")
    return json.loads(content) if content.strip() else []


def write_log_entry(
    log_path: str,
    mail_id: str,
    mail_subject: str,
    mail_sender: str,
    action: Action,
    action_justification: str,
    approval: Approval,
    received: str,
    mail_type: str = "",
    alert_key: str = "",
    client: str = "",
    ci: str = "",
    event: str = "",
    priority: str = "",
) -> dict[str, str]:
    """Append one decision to the log and return the new entry. Existing entries stay unchanged."""
    if action not in get_args(Action):
        raise ValueError(f"Invalid action: {action!r}")
    if approval not in get_args(Approval):
        raise ValueError(f"Invalid approval: {approval!r}")

    entry = {
        "mailId": mail_id,
        "mailSubject": mail_subject,
        "mailSender": mail_sender,
        "action": action,
        "actionJustification": action_justification,
        "approval": approval,
        "received": received,
        "mailType": mail_type,
        "alertKey": alert_key,
        "client": client,
        "ci": ci,
        "event": event,
        "priority": priority,
    }
    entries = read_log(log_path)
    entries.append(entry)
    Path(log_path).write_text(
        json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return entry


def build_alert_key(mail_sender: str, ci: str, event: str, affected_object: str) -> str:
    """Return the same key for the same alert, regardless of case, spaces and punctuation."""
    parts = (mail_sender, ci, event, affected_object)
    return "|".join("".join(c for c in part.lower() if c.isalnum()) for part in parts)


def ignore_needs_approval(
    entries: list[dict[str, str]], alert_key: str, received: str, threshold: int
) -> bool:
    """Return True if ignoring this alert would be the nth time in a row (n = threshold).

    A recovery or an approved ignore restarts the count. Emails are counted in the order
    they were received, because the agent may process them in a different order.
    """
    timeline = [
        (datetime.fromisoformat(e["received"]), e["mailType"] == "recovery" or e["approval"] == "Yes")
        for e in entries
        if e["alertKey"] == alert_key and e["action"] == "Ignore" and e["approval"] != "Rejected"
    ]
    timeline.append((datetime.fromisoformat(received), False))

    count = 0
    for _, restarts_count in sorted(timeline, key=lambda item: item[0]):
        count = 0 if restarts_count else count + 1
        if count >= threshold:
            return True
    return False
