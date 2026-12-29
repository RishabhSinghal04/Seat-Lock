import logging
from collections.abc import Iterator
from io import StringIO
from pathlib import Path
from queue import Queue
from threading import Event, Timer
from typing import Any, override

import pytest
from app.core.logging_config import (
    _BlockingStopListener,
    _DroppingQueueHandler,
    get_logger,
    setup_logging,
    shutdown_logging,
)
from orjson import loads
from structlog import contextvars, reset_defaults


@pytest.fixture(autouse=True)
def clean_logging() -> Iterator[None]:
    yield
    shutdown_logging()
    contextvars.clear_contextvars()
    reset_defaults()


def read_log(path: Path) -> list[dict[str, Any]]:
    shutdown_logging()  # flush the queue before reading
    return [loads(line) for line in path.read_bytes().splitlines()]


def make_record(message: str) -> logging.LogRecord:
    # The listener needs a real level number.
    return logging.makeLogRecord({"msg": message, "levelno": logging.INFO})


def test_exception_details_reach_the_file(tmp_path: Path) -> None:
    path: Path = tmp_path / "app.log"
    setup_logging(level=logging.INFO, file_path=path)

    try:
        raise ValueError("boom")
    except ValueError:
        get_logger("test").exception("failed")

    [entry] = read_log(path)
    assert entry["message"] == "failed"
    assert entry["exception"][0]["exc_type"] == "ValueError"


def test_stdlib_logs_keep_request_context(tmp_path: Path) -> None:
    path: Path = tmp_path / "app.log"
    setup_logging(level=logging.INFO, file_path=path)
    contextvars.bind_contextvars(request_id="abc")

    logging.getLogger("third_party").info("hello %s", "world")
    contextvars.clear_contextvars()  # the value was already captured

    [entry] = read_log(path)
    assert entry["message"] == "hello world"
    assert entry["request_id"] == "abc"


def test_full_queue_drops_records_without_error() -> None:
    log_queue: Queue[logging.LogRecord] = Queue(maxsize=1)
    handler = _DroppingQueueHandler(log_queue)

    handler.handle(logging.makeLogRecord({"msg": "kept"}))
    handler.handle(logging.makeLogRecord({"msg": "dropped"}))

    assert log_queue.qsize() == 1
    assert log_queue.get_nowait().getMessage() == "kept"


def test_stop_waits_when_the_queue_is_full() -> None:
    busy, release = Event(), Event()
    written: list[str] = []

    class SlowHandler(logging.Handler):
        @override
        def emit(self, record: logging.LogRecord) -> None:
            busy.set()
            release.wait(timeout=2)  # acts like a stalled disk
            written.append(record.getMessage())

    log_queue: Queue[logging.LogRecord | None] = Queue(maxsize=1)
    listener = _BlockingStopListener(log_queue, SlowHandler())
    listener.start()
    log_queue.put(make_record("first"))
    assert busy.wait(timeout=2)
    log_queue.put(make_record("second"))  # queue is now full

    Timer(0.1, release.set).start()
    listener.stop()

    assert written == ["first", "second"]


def test_bad_log_path_does_not_stop_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = StringIO()
    monkeypatch.setattr("app.core.logging_config.stdout", output)
    blocker: Path = tmp_path / "not_a_folder"
    blocker.write_text("x")

    setup_logging(level=logging.INFO, file_path=blocker / "app.log")
    shutdown_logging()

    assert "file logging disabled" in output.getvalue()
