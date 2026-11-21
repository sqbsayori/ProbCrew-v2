"""持久 SQLite 队列的单后台 worker。"""
from __future__ import annotations

import threading
from typing import Any

from app.core.config import Settings
from app.rag import indexer, repository

_lock = threading.Lock()
_thread: "threading.Thread | None" = None
_stop: "threading.Event | None" = None
_wake: "threading.Event | None" = None
_settings: "Settings | None" = None


def _loop(settings: Settings, stop: threading.Event, wake: threading.Event) -> None:
    while not stop.is_set():
        wake.wait(timeout=1.0)
        wake.clear()
        if stop.is_set():
            break
        while not stop.is_set() and indexer.process_next(settings):
            pass


def start(settings: Settings) -> None:
    global _thread, _stop, _wake, _settings
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        conn = repository.initialize(settings)
        try:
            repository.reset_running_jobs(conn)
        finally:
            conn.close()
        _settings = settings
        _stop = threading.Event()
        _wake = threading.Event()
        _thread = threading.Thread(target=_loop, args=(settings, _stop, _wake), name="rag-worker", daemon=True)
        _thread.start()


def wake() -> None:
    if _wake is not None:
        _wake.set()


def stop(timeout: float = 5.0) -> None:
    global _thread, _stop, _wake, _settings
    with _lock:
        if _stop is not None:
            _stop.set()
        if _wake is not None:
            _wake.set()
        thread = _thread
        _thread = None
        _stop = None
        _wake = None
        _settings = None
    if thread is not None:
        thread.join(timeout=timeout)


def status() -> "dict[str, Any]":
    return {
        "running": bool(_thread is not None and _thread.is_alive()),
        "index_path": str(_settings.rag_index_path) if _settings else None,
    }


__all__ = ["start", "status", "stop", "wake"]
