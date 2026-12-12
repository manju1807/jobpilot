"""UserPromptSubmit hook: record an Autopilot batch approval the user typed themselves.

Autopilot's one approval per batch must come from the user, not from the model, a web
page or a tool result. Claude Code runs this hook on every prompt the user submits, with
the prompt text on stdin. When the prompt says "yes, apply batch N" (any letter case,
comma optional), the hook writes ``<state>/autopilot-approval.json``::

    {"batch_id": N, "at": "<UTC time>"}

``autopilot approve N`` accepts the batch only when that file names N and is at most 30
minutes old, and deletes it (one use). Claude's own file and shell tools cannot read or
write the file (the secrets guard denies them), so only a typed prompt creates it.

Prints nothing, never blocks the prompt, always exits 0. Standard library only.
Run by hooks/run-python.mjs ("prompt" mode).
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, TextIO

STATE_ENV = "JOBWISE_STATE"
DEFAULT_STATE_NAME = ".jobwise"
APPROVAL_FILE = "autopilot-approval.json"
APPROVAL_RE = re.compile(r"(?<![a-z])yes,?\s+apply\s+batch\s+#?(\d{1,9})(?!\d)", re.IGNORECASE)


def state_dir(env: Mapping[str, str]) -> Path:
    value = env.get(STATE_ENV, "").strip()
    return Path(os.path.expandvars(value)).expanduser() if value else Path.home() / DEFAULT_STATE_NAME


def approved_batch(prompt: str) -> int | None:
    """The batch id in "yes, apply batch N", or None (several different ids: None)."""
    ids = {int(match) for match in APPROVAL_RE.findall(prompt or "")}
    return ids.pop() if len(ids) == 1 else None


def record(raw: str, env: Mapping[str, str]) -> bool:
    payload = json.loads(raw)
    prompt = payload.get("prompt") if isinstance(payload, dict) else None
    batch_id = approved_batch(prompt) if isinstance(prompt, str) else None
    folder = state_dir(env)
    if batch_id is None or not folder.is_dir():
        return False
    value = {"batch_id": batch_id, "at": datetime.now(timezone.utc).isoformat()}
    fd, tmp = tempfile.mkstemp(prefix=APPROVAL_FILE + ".", suffix=".tmp", dir=str(folder))
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(value) + "\n")
    os.replace(tmp, folder / APPROVAL_FILE)
    return True


def main(stdin: TextIO | None = None, env: Mapping[str, str] | None = None) -> int:
    try:
        record((stdin or sys.stdin).read(), os.environ if env is None else env)
    except Exception as exc:  # noqa: BLE001 - a prompt hook must never block the user
        sys.stderr.write(f"Jobwise approval hook skipped: {type(exc).__name__}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
