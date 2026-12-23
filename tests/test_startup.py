"""Pomo starts: the whole app is built, the way main.py builds it, with a fresh data folder.

1.16.0 to 1.16.2 crashed here on every launch (the timers asked which agents were connected before
the app had set that up), and no test built the whole app. It runs in a Python of its own, so its
timers and threads can't reach the other tests, and nothing outside it is touched: no global
hotkeys, no media watcher, Pomo's own pipe name left alone, start-up entry only pretended."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r"""
import os, sys
from pathlib import Path
from unittest import mock
sys.path.insert(0, sys.argv[1])
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

app = QApplication([])
from pomodoro import agents, hotkeys, media, winutil
for patch in (mock.patch.object(agents, "pipe_name", lambda: f"pomo-startup-test-{os.getpid()}"),
              mock.patch.object(media, "available", lambda: False),
              mock.patch.object(winutil, "starts_with_windows", lambda: False),
              mock.patch.object(winutil, "set_start_with_windows", lambda on: None),
              mock.patch.object(hotkeys.GlobalHotkeys, "register", lambda self, bindings: {})):
    patch.start()
from pomodoro.app import PomoApp

ctrl = PomoApp(app, Path(sys.argv[2]))
QTest.qWait(300)
shown, more = ctrl.island._crew()
print("STARTED", ctrl.settings.display_mode, [getattr(m, "agent", "?") for m in shown], flush=True)
os._exit(0)
"""


class StartupTests(unittest.TestCase):
    def start(self, settings_json: str | None = None) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name) / "Pomo"
        if settings_json is not None:
            data.mkdir()
            (data / "settings.json").write_text(settings_json, encoding="utf-8")
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        env.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
        done = subprocess.run([sys.executable, "-c", SCRIPT, str(ROOT), str(data)], env=env,
                              capture_output=True, text=True, timeout=120)
        started = [line for line in done.stdout.splitlines() if line.startswith("STARTED")]
        self.assertTrue(started, f"Pomo didn't start:\n{done.stderr[-3000:]}")
        return started[0]

    def test_a_first_launch(self):
        line = self.start()
        self.assertIn("island", line)
        for agent in ("claude", "codex", "gemini"):  # every agent's mochi, connected or not
            self.assertIn(agent, line)

    def test_with_the_orb(self):
        self.assertIn("orb", self.start('{"display_mode": "orb", "welcomed": true}'))


if __name__ == "__main__":
    unittest.main()
