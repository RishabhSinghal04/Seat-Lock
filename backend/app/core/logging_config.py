import logging
import sys
from collections.abc import Sequence
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any, Final, TextIO

import orjson
import structlog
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


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)


def setup_logging(
    *,
    level: int,
    backup_count: int = 0,
    file_path: Path | None = None,
    noisy_loggers: Sequence[str] = _NOISY_LOGGERS,
) -> None:
    pre_chain = _shared_processors()
    _configure_structlogger(pre_chain)

    handlers: list[logging.Handler] = [
        _stdout_handler(pre_chain, pretty=sys.stdout.isatty()),
    ]
    if file_path is not None:
        handlers.append(_file_handler(file_path, backup_count, pre_chain))

    logging.basicConfig(level=level, handlers=handlers, force=True)
    logging.captureWarnings(capture=True)
    _quiet(noisy_loggers)


def _stdout_handler(
    pre_chain: Sequence[Processor], *, pretty: bool
) -> logging.StreamHandler[TextIO]:
    handler: logging.StreamHandler[TextIO] = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        _console_formatter(pre_chain) if pretty else _json_formatter(pre_chain)
    )
    return handler


def _file_handler(
    path: Path, backup_count: int, pre_chain: Sequence[Processor]
) -> TimedRotatingFileHandler:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = TimedRotatingFileHandler(
            filename=path,
            when="d",
            interval=7,
            backupCount=backup_count,
            encoding="utf-8",
            utc=True,
            delay=True,
        )
    except OSError as exc:
        raise RuntimeError(f"cannot open log file {str(path)!r}: {exc}") from exc
    handler.setFormatter(_json_formatter(pre_chain=pre_chain))
    return handler


def _shared_processors() -> list[Processor]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]


def _configure_structlogger(pre_chain: Sequence[Processor]) -> None:
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *pre_chain,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def _console_formatter(pre_chain: Sequence[Processor]) -> ProcessorFormatter:
    return ProcessorFormatter(
        processors=[
            ProcessorFormatter.remove_processors_meta,
            structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty()),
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
    return orjson.dumps(
        event_dict, default=kwargs.get("default", repr), option=orjson.OPT_NON_STR_KEYS
    ).decode(encoding="utf-8")


def _quiet(logger_names: Sequence[str]) -> None:
    for name in logger_names:
        logging.getLogger(name).setLevel(logging.WARNING)
