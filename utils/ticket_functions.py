"""Create demo tickets as JSON files."""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, get_args

Priority = Literal["hoch", "mittel", "niedrig"]


def create_ticket(
    tickets_path: str,
    mail_id: str,
    client: str,
    ci: str,
    title: str,
    description: str,
    priority: Priority,
) -> dict[str, str]:
    """Create a ticket for an email as Ticket_<guid>.json and return the ticket.

    client: the customer the email belongs to.
    ci: the affected configuration item, e.g. "SRV-DB01". Use "Unknown" if the email does not name it.
    """
    if priority not in get_args(Priority):
        raise ValueError(f"Invalid priority: {priority!r}")

    ticket_id = str(uuid.uuid4())
    ticket = {
        "ticketId": ticket_id,
        "mailId": mail_id,
        "client": client,
        "ci": ci,
        "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "title": title,
        "description": description,
        "priority": priority,
        "status": "offen",
    }
    path = Path(tickets_path) / f"Ticket_{ticket_id}.json"
    path.write_text(json.dumps(ticket, ensure_ascii=False, indent=2), encoding="utf-8")
    return ticket
