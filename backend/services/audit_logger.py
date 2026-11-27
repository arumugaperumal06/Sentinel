import json
import threading

from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class AuditLogger:

    def __init__(self):

        # Locate the backend directory independently
        # of the terminal's current working directory.
        backend_dir = Path(__file__).resolve().parent.parent

        self.log_file = backend_dir / "logs" / "audit.jsonl"

        # Create the logs directory if it doesn't exist.
        self.log_file.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        # Prevent simultaneous threads from writing
        # to the log file at the same time.
        self._lock = threading.Lock()

    def record_event(
        self,
        *,
        action: str,
        actor: str,
        target: dict[str, Any] | None,
        outcome: str,
        reason: str | None = None
    ):

        event = {
            "timestamp": datetime.now(
                timezone.utc
            ).isoformat(),

            "actor": actor,
            "action": action,
            "target": target,
            "outcome": outcome
        }

        if reason is not None:
            event["reason"] = reason

        # Convert the event dictionary into JSON.
        log_entry = json.dumps(
            event,
            ensure_ascii=False
        )

        # Append one JSON object per line.
        with self._lock:
            with self.log_file.open(
                "a",
                encoding="utf-8"
            ) as file:
                file.write(log_entry + "\n")

        return event