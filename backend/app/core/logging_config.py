import logging
from atexit import register
from collections.abc import Sequence
from contextlib import suppress
from copy import copy
from datetime import UTC, datetime
from logging.handlers import QueueHandler, QueueListener, TimedRotatingFileHandler
from os import fsync
from pathlib import Path
from queue import Full, Queue
from sys import exc_info, stdout
from typing import Any, Final, TextIO, override

import structlog
from orjson import OPT_NON_STR_KEYS, dumps
from structlog.processors import EventRenamer, ExceptionRenderer, JSONRenderer
from structlog.stdlib import ProcessorFormatter
from structlog.tracebacks import ExceptionDictTransformer
from structlog.typing import EventDict, Processor

_NOISY_LOGGERS: Final[tuple[str, ...]] = (
    "watchfiles",
    "asyncpg",
    "sqlalchemy.engine",
    "sqlalchemy.pool",
)
# Granian and Uvicorn add their own loggers: send them through our handlers instead of their defaults.
_SERVER_LOGGERS: Final[tuple[str, ...]] = (
    "_granian",
    "granian.access",
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
)
_QUEUE_SIZE: Final[int] = 10_000
_FSYNC_LEVEL: Final[int] = logging.WARNING
_listeners: Final[list[QueueListener]] = []


class _DroppingQueueHandler(QueueHandler):
    """Never blocks the app: if the queue is full, drop the record."""

    @override
    def prepare(self, record: logging.LogRecord) -> logging.LogRecord:
        # structlog records are already complete, and their dict must stay a dict.
        if isinstance(record.msg, dict):
            return record
        # Stdlib records: capture message and context in the calling thread.
        prepared = copy(record)
        prepared.msg = record.getMessage()
        prepared.args = None
        prepared.__dict__["log_context"] = structlog.contextvars.get_contextvars()
        return prepared

    @override
    def enqueue(self, record: logging.LogRecord) -> None:
        with suppress(Full):
            self.queue.put_nowait(record)


class _BlockingStopListener(QueueListener):
    """Waits for free space on stop, instead of raising `queue.Full`."""

    def __init__(
        self, log_queue: Queue[logging.LogRecord | None], *handlers: logging.Handler
    ) -> None:
        super().__init__(log_queue, *handlers, respect_handler_level=True)
        self._log_queue: Queue[logging.LogRecord | None] = log_queue

    @override
    def enqueue_sentinel(self) -> None:
        self._log_queue.put(None)  # None is the listener's "stop" signal


class _DurableFileHandler(TimedRotatingFileHandler):
    """fsyncs warnings and errors so they survive a power cut, not just a process crash."""

    @override
    def emit(self, record: logging.LogRecord) -> None:
        super().emit(record)
        if record.levelno >= _FSYNC_LEVEL and self.stream is not None:
            with suppress(OSError, ValueError):
                fsync(self.stream.fileno())


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)


def setup_logging(
    *,
    level: int,
    backup_count: int = 0,
    file_path: Path | None = None,
    noisy_loggers: Sequence[str] = _NOISY_LOGGERS,
) -> None:
    _configure_structlogger()
    pre_chain = _foreign_processors()
    handlers: list[logging.Handler] = [
        _stdout_handler(pre_chain, pretty=stdout.isatty()),
    ]

    file_error: OSError | None = None
    if file_path is not None:
        try:
            handlers.append(_file_handler(file_path, backup_count, pre_chain))
        except OSError as exc:
            file_error = exc
    shutdown_logging()  # stop an earlier listener, if there is one

    log_queue: Queue[logging.LogRecord | None] = Queue(maxsize=_QUEUE_SIZE)
    listener = _BlockingStopListener(log_queue, *handlers)
    listener.start()
    _listeners.append(listener)
    logging.basicConfig(
        level=level, handlers=[_DroppingQueueHandler(log_queue)], force=True
    )

    listener = QueueListener(log_queue, *handlers, respect_handler_level=True)
    logging.captureWarnings(capture=True)
    _route_to_root(_SERVER_LOGGERS)
    _quiet(noisy_loggers)

    if file_error is not None:
        get_logger(__name__).error(
            "file logging disabled", path=str(file_path), error=str(file_error)
        )


def shutdown_logging() -> None:
    while _listeners:
        listener = _listeners.pop()
        listener.stop()  # writes what is left in the queue
        for handler in listener.handlers:
            handler.close()


register(shutdown_logging)


def _stdout_handler(
    pre_chain: Sequence[Processor], *, pretty: bool
) -> logging.StreamHandler[TextIO]:
    handler: logging.StreamHandler[TextIO] = logging.StreamHandler(stdout)
    handler.setFormatter(
        _console_formatter(pre_chain) if pretty else _json_formatter(pre_chain)
    )
    return handler


def _file_handler(
    path: Path, backup_count: int, pre_chain: Sequence[Processor]
) -> _DurableFileHandler:
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = _DurableFileHandler(
        filename=path,
        when="W6",
        backupCount=backup_count,
        encoding="utf-8",
        utc=True,
        delay=True,
    )
    handler.setFormatter(_json_formatter(pre_chain=pre_chain))
    return handler


def _shared_processors() -> list[Processor]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]


def _foreign_processors() -> list[Processor]:
    return [
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        _restore_caller_state,
    ]


def _restore_caller_state(_: Any, __: str, event_dict: EventDict) -> EventDict:
    record: logging.LogRecord = event_dict["_record"]
    context: dict[str, Any] = record.__dict__.get("log_context", {})
    for key, value in context.items():
        event_dict.setdefault(key, value)
    # The time of the log call, not the time of writing.
    created: datetime = datetime.fromtimestamp(record.created, tz=UTC)
    event_dict["timestamp"] = created.isoformat().replace("+00:00", "Z")
    return event_dict


def _resolve_exc_info(_: Any, __: str, event_dict: EventDict) -> EventDict:
    """Capture the exception in the calling thread; the listener thread has none."""
    if event_dict.get("exc_info") is True:
        event_dict["exc_info"] = exc_info()
    return event_dict


def _configure_structlogger() -> None:
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *_shared_processors(),
            _resolve_exc_info,
            ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def _console_formatter(pre_chain: Sequence[Processor]) -> ProcessorFormatter:
    return ProcessorFormatter(
        processors=[
            ProcessorFormatter.remove_processors_meta,
            structlog.dev.ConsoleRenderer(colors=stdout.isatty()),
        ],
        foreign_pre_chain=pre_chain,
    )


def _json_formatter(
    pre_chain: Sequence[Processor], renamer: str = "message"
) -> ProcessorFormatter:
    return ProcessorFormatter(
        processors=[
            ProcessorFormatter.remove_processors_meta,
            ExceptionRenderer(ExceptionDictTransformer(show_locals=False)),
            EventRenamer(renamer),
            JSONRenderer(serializer=_orjson_serializer),
        ],
        foreign_pre_chain=pre_chain,
    )


def _orjson_serializer(event_dict: EventDict, **kwargs: Any) -> str:
    try:
        return dumps(
            event_dict, default=kwargs.get("default", repr), option=OPT_NON_STR_KEYS
        ).decode(encoding="utf-8")
    except TypeError:
        return dumps({k: repr(v) for k, v in event_dict.items()}).decode(
            encoding="utf-8"
        )


def _route_to_root(logger_names: Sequence[str]) -> None:
    for name in logger_names:
        logger: logging.Logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True


def _quiet(logger_names: Sequence[str]) -> None:
    for name in logger_names:
        logging.getLogger(name).setLevel(logging.WARNING)
