"""crash.log: a crash in native code leaves every thread's stack, and Qt's thread warnings, in the data folder."""
import faulthandler
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401 - the QApplication
from pomodoro import crashlog

ROOT = Path(__file__).resolve().parents[1]


class CrashLogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "Pomo"
        self.addCleanup(self.restore)

    def restore(self):
        from PySide6.QtCore import qInstallMessageHandler

        qInstallMessageHandler(None)
        if crashlog._file is not None:
            crashlog._file.close()
            crashlog._file = None
        if sys.stderr is not None:
            faulthandler.enable()  # back to the test run's own
        else:
            faulthandler.disable()

    def test_a_note_for_each_start(self):
        path = crashlog.install(self.dir, "9.9.9")
        self.assertEqual(path, self.dir / "crash.log")
        self.assertTrue(faulthandler.is_enabled())
        self.assertIn("=== Pomo 9.9.9 started", path.read_text(encoding="utf-8"))

    def test_qt_warnings_about_threads_are_kept(self):
        from PySide6.QtCore import qWarning

        path = crashlog.install(self.dir, "9.9.9")
        qWarning("QObject::killTimer: Timers cannot be stopped from another thread")
        qWarning("something harmless")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Qt: QObject::killTimer: Timers cannot be stopped from another thread", text)
        self.assertNotIn("something harmless", text)

    def test_errors_no_one_caught_are_kept(self):
        import contextlib
        import io
        import threading

        path = crashlog.install(self.dir, "9.9.9")
        shown = io.StringIO()
        with contextlib.redirect_stderr(shown):  # they still show where they used to
            try:
                raise ValueError("a button's handler broke")
            except ValueError:
                sys.excepthook(*sys.exc_info())

            def work():
                raise KeyError("a worker broke")

            worker = threading.Thread(target=work, name="pomo-test-worker")
            worker.start()
            worker.join()
        text = path.read_text(encoding="utf-8")
        self.assertIn("Python error:", text)
        self.assertIn("ValueError: a button's handler broke", text)
        self.assertIn("Python error in thread pomo-test-worker:", text)
        self.assertIn("KeyError: 'a worker broke'", text)
        self.assertIn("a button's handler broke", shown.getvalue())

    def test_a_long_log_keeps_its_newest_half(self):
        self.dir.mkdir(parents=True)
        (self.dir / "crash.log").write_bytes(b"old\n" * (crashlog.KEEP_BYTES // 2) + b"newest\n")
        path = crashlog.install(self.dir, "9.9.9")
        data = path.read_bytes()
        self.assertLess(len(data), crashlog.KEEP_BYTES // 2 + 200)
        self.assertIn(b"newest", data)

    def test_a_crash_leaves_every_threads_stack(self):
        script = ("import sys, threading, faulthandler\n"
                  f"sys.path.insert(0, {str(ROOT)!r})\n"
                  "from pomodoro import crashlog\n"
                  f"crashlog.install(__import__('pathlib').Path({str(self.dir)!r}), '9.9.9')\n"
                  "threading.Thread(target=threading.Event().wait, name='pomo-waiting', daemon=True).start()\n"
                  "def crash_here():\n"
                  "    faulthandler._sigsegv()\n"
                  "crash_here()\n")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONFAULTHANDLER"}
        done = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, timeout=60)
        self.assertNotEqual(done.returncode, 0)
        text = (self.dir / "crash.log").read_text(encoding="utf-8", errors="replace")
        self.assertIn("=== Pomo 9.9.9 started", text)
        self.assertIn("Segmentation fault", text)
        self.assertIn("crash_here", text)       # where it died
        self.assertIn("\nThread 0x", text)      # and the other threads (only newer Pythons add their names)
        self.assertIn(" in wait", text)


if __name__ == "__main__":
    unittest.main()
