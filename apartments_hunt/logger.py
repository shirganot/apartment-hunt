import json
import logging
from datetime import datetime, timezone

from supabase import Client

_BUILTIN_LOG_FIELDS = frozenset({
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "message", "taskName",
})

_supabase_handler: "SupabaseLogHandler | None" = None


def _extract_context(record: logging.LogRecord) -> dict:
    return {k: v for k, v in record.__dict__.items() if k not in _BUILTIN_LOG_FIELDS}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        record.message = record.getMessage()
        entry: dict = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "msg": record.message,
        }
        context = _extract_context(record)
        if context:
            entry["ctx"] = context
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        try:
            return json.dumps(entry)
        except TypeError:
            entry.get("ctx") and entry.update(ctx={k: str(v) for k, v in entry["ctx"].items()})
            return json.dumps(entry)


class SupabaseLogHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self._records: list[dict] = []
        self._client: Client | None = None
        self._run_id: str | None = None

    def configure(self, client: Client, run_id: str) -> None:
        self._client = client
        self._run_id = run_id

    def emit(self, record: logging.LogRecord) -> None:
        logged_at = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        context = _extract_context(record) or None
        self._records.append({
            "logged_at": logged_at,
            "level": record.levelname,
            "message": record.getMessage(),
            "context": context,
        })

    def flush_to_supabase(self, batch_size: int = 100) -> None:
        if not self._client or not self._run_id or not self._records:
            return
        log_rows = [{"run_id": self._run_id, **record} for record in self._records]
        self._records.clear()
        for batch_start in range(0, len(log_rows), batch_size):
            try:
                self._client.table("run_log_entries").insert(log_rows[batch_start : batch_start + batch_size]).execute()
            except Exception:
                pass  # never recurse into the logger from inside a log handler


def setup_logging() -> None:
    global _supabase_handler
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    _supabase_handler = SupabaseLogHandler()
    _supabase_handler.setLevel(logging.INFO)
    logging.getLogger("apartments_hunt").addHandler(_supabase_handler)


def configure_supabase_logging(client: Client, run_id: str) -> None:
    if _supabase_handler is not None:
        _supabase_handler.configure(client, run_id)


def flush_supabase_logs() -> None:
    if _supabase_handler is not None:
        _supabase_handler.flush_to_supabase()


def get_logger() -> logging.Logger:
    return logging.getLogger("apartments_hunt")
