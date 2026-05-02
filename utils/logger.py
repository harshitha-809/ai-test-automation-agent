"""
utils/logger.py
---------------
Structured JSON logger for the agent.

Outputs one JSON object per line (NDJSON / JSON Lines format),
which makes logs easy to ingest into tools like Datadog, Splunk,
or simply grep/parse with jq.

Each log entry includes:
- timestamp (ISO 8601)
- level
- name (logger identifier)
- message
- optional **extra fields passed by the caller
"""

import json
import logging
import sys
from datetime import datetime, timezone


class JSONFormatter(logging.Formatter):
    """Formats a LogRecord as a single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Merge any extra kwargs passed via logger.info(..., extra={...})
        for key, value in record.__dict__.items():
            if key not in logging.LogRecord.__dict__ and not key.startswith("_"):
                entry[key] = value

        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)

        return json.dumps(entry)


class AgentLogger:
    """
    Thin facade over stdlib logging that:
    1. Writes JSON-formatted logs to stdout
    2. Optionally mirrors logs to a file (set LOG_FILE env var)
    3. Respects LOG_LEVEL env var (default: INFO)
    """

    def __init__(self, name: str = "agent"):
        import os
        self._logger = logging.getLogger(name)
        level = os.getenv("LOG_LEVEL", "INFO").upper()
        self._logger.setLevel(getattr(logging, level, logging.INFO))

        if not self._logger.handlers:
            # Console handler
            ch = logging.StreamHandler(sys.stdout)
            ch.setFormatter(JSONFormatter())
            self._logger.addHandler(ch)

            # Optional file handler
            log_file = os.getenv("LOG_FILE")
            if log_file:
                fh = logging.FileHandler(log_file)
                fh.setFormatter(JSONFormatter())
                self._logger.addHandler(fh)

        self._logger.propagate = False

    def info(self, msg: str, **extra):
        self._logger.info(msg, extra=extra)

    def warning(self, msg: str, **extra):
        self._logger.warning(msg, extra=extra)

    def error(self, msg: str, **extra):
        self._logger.error(msg, extra=extra)

    def debug(self, msg: str, **extra):
        self._logger.debug(msg, extra=extra)
