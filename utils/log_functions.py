"""Read and write the decision log (append only)."""

import json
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
    }
    entries = read_log(log_path)
    entries.append(entry)
    Path(log_path).write_text(
        json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return entry
