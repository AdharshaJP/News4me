"""Structured JSON logging. Never log passwords, tokens, API keys or request bodies."""
import json
import logging
import re
import sys
from datetime import datetime, timezone

_SECRET = re.compile(r"(?i)(password|token|secret|api[_-]?key|authorization)(['\"]?\s*[:=]\s*['\"]?)([^\s,'\"}]+)")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": _SECRET.sub(r"\1\2[REDACTED]", record.getMessage()),
        }
        extra = getattr(record, "ctx", None)
        if extra:
            payload.update(extra)
        if record.exc_info:
            payload["exc"] = _SECRET.sub(r"\1\2[REDACTED]", self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def log_event(logger: logging.Logger, event: str, level: int = logging.INFO, **ctx) -> None:
    """Log a named event with structured context."""
    logger.log(level, event, extra={"ctx": {"event": event, **ctx}})
