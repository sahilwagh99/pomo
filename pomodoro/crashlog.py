"""If Pomo dies, it leaves a note: crash.log in the data folder.

The packaged app has no console, so a crash in native code (Qt, Windows) would otherwise leave nothing
but a line in Windows' event log. With this, the Python stack of every thread at the moment of the
crash goes to crash.log, and so do Qt's fatal messages and its warnings about threads, which come just
before the crashes they cause ("Timers cannot be stopped from another thread"), and Python errors no
one caught (in a button's handler, or a worker thread), which Pomo outlives but which would otherwise
go nowhere."""
from __future__ import annotations

import faulthandler
import sys
import threading
import time
import traceback
from pathlib import Path

LOG_NAME = "crash.log"
KEEP_BYTES = 256 * 1024  # past this, the older half goes

_file = None  # stays open: faulthandler writes to it from the crash itself
_hooked = False


def install(data_dir: Path, version: str) -> Path | None:
    """Start logging to data_dir/crash.log; returns its path (None when the folder can't be written)."""
    global _file
    path = Path(data_dir) / LOG_NAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > KEEP_BYTES:
            path.write_bytes(path.read_bytes()[-(KEEP_BYTES // 2):])
        log = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        return None
    if _file is not None:
        _file.close()
    _file = log
    write(f"\n=== Pomo {version} started {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    faulthandler.enable(file=log, all_threads=True)
    _watch_qt()
    _watch_python()
    return path


def write(text: str) -> None:
    if _file is not None:
        try:
            _file.write(text)
        except (OSError, ValueError):
            pass


def _watch_python() -> None:
    """Uncaught Python errors go to crash.log too, then on to whatever showed them before."""
    global _hooked
    if _hooked:
        return
    _hooked = True
    before, before_thread = sys.excepthook, threading.excepthook

    def hook(kind, value, tb) -> None:
        if not issubclass(kind, KeyboardInterrupt):
            write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Python error:\n"
                  + "".join(traceback.format_exception(kind, value, tb)))
        before(kind, value, tb)

    def thread_hook(args) -> None:
        if args.exc_type is not SystemExit:
            name = args.thread.name if args.thread is not None else "?"
            write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Python error in thread {name}:\n"
                  + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        before_thread(args)

    sys.excepthook, threading.excepthook = hook, thread_hook


def _watch_qt() -> None:
    from PySide6.QtCore import QCoreApplication, QtMsgType, qInstallMessageHandler

    def handler(kind, context, message: str) -> None:
        if kind in (QtMsgType.QtFatalMsg, QtMsgType.QtCriticalMsg) or "thread" in message.lower():
            write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} Qt: {message}\n")
        if sys.stderr is not None:  # a run from source still shows Qt's messages
            try:
                sys.stderr.write(message + "\n")
            except (OSError, ValueError):
                pass

    qInstallMessageHandler(handler)
    app = QCoreApplication.instance()
    if app is not None:  # Qt's last words at exit go to its own handler, not to Python on its way out
        app.aboutToQuit.connect(lambda: qInstallMessageHandler(None))
