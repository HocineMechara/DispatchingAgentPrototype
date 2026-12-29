"""Read demo emails."""

import json
from pathlib import Path


def read_mails(mails_path: str) -> list[dict[str, str]]:
    """Return all emails from the mail file. An empty file returns an empty list."""
    content = Path(mails_path).read_text(encoding="utf-8")
    return json.loads(content) if content.strip() else []
