"""Bug fixes install themselves while you're away; anything bigger still asks."""
import tempfile
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import tests  # noqa: F401 - the QApplication
from pomodoro import app as app_module
from pomodoro import updater
from pomodoro.app import PomoApp
from pomodoro.config import Settings
from pomodoro.engine import Mode, State

CURRENT = "1.17.0"


class Window:
    def __init__(self, visible=True):
        self.visible = visible

    def isVisible(self):
        return self.visible


def make_app(tmp: Path, version="1.17.1", ready_ago=timedelta(minutes=5)):
    installer = tmp / f"Pomo-Setup-{version}.exe"
    installer.write_bytes(b"MZ")
    s = Settings()
    s.update_version, s.update_file, s.update_page, s.update_notes = version, str(installer), "https://x/r", "- a fix"
    s.update_ready_at = (datetime.now() - ready_ago).replace(microsecond=0).isoformat()
    calls = []
    app = SimpleNamespace(
        settings=s, update_mode="installer", _updating=False, _approval_queue=[], _update_snooze=0.0,
        _update_toasted="", _quiet_news=None, theme=None, QUIET_WINDOWS=PomoApp.QUIET_WINDOWS,
        engine=SimpleNamespace(state=State.IDLE, mode=Mode.FOCUS),
        toast=SimpleNamespace(showing=False, show_message=lambda title, *a, **k: calls.append(("card", title))),
        view=SimpleNamespace(isVisible=lambda: True, anchor_rect_global=lambda: None, celebrate=lambda: None,
                             pomo=SimpleNamespace(hello=lambda: None)),
        notifier=SimpleNamespace(toast=lambda title, *a, **k: calls.append(("windows", title)) or True),
        _approval_on_screen=lambda: False,
        save_settings=lambda: None, _save_now=lambda: None, quit=lambda: calls.append(("quit",)),
        _tell_about_update=lambda: calls.append(("tell",)),
        _open_page=lambda url: None, _clear_update=lambda: None, _update_later=lambda: None,
        _open_update_page=lambda: None,
    )
    for name in ("update_ready", "quiet_update_due", "_quiet_moment", "_update_waits", "_offer_update_card",
                 "install_update", "_after_update", "_maybe_quiet_news", "_maybe_offer_update"):
        setattr(app, name, types.MethodType(getattr(PomoApp, name), app))
    return app, calls


class QuietUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.data_dir = self.tmp
        patches = [mock.patch.object(app_module, "APP_VERSION", CURRENT),
                   mock.patch.object(app_module, "mode_color", lambda *a: None),
                   mock.patch.object(updater, "app_dir", lambda: self.tmp / "app")]
        self.idle = mock.patch.object(app_module, "idle_seconds", return_value=600)  # away
        patches.append(self.idle)
        self.launch = mock.patch.object(updater, "launch_installer", return_value=True)
        patches.append(self.launch)
        self.mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        self.idle_mock, self.launch_mock = self.mocks[3], self.mocks[4]

    def make(self, **kw):
        app, calls = make_app(self.tmp, **kw)
        app.data_dir = self.data_dir
        return app, calls

    def test_a_bug_fix_goes_in_while_you_are_away(self):
        app, calls = self.make()
        app._maybe_offer_update()
        self.launch_mock.assert_called_once()
        self.assertIn(("quit",), calls)
        self.assertTrue(app.settings.quiet_updated)
        self.assertEqual(app.settings.last_version, CURRENT)
        self.assertNotIn("card", [c[0] for c in calls])

    def test_a_feature_release_still_asks(self):
        app, calls = self.make(version="1.18.0")
        self.assertFalse(app.quiet_update_due())
        app._maybe_offer_update()
        self.launch_mock.assert_not_called()

    def test_not_while_you_are_here(self):
        self.idle_mock.return_value = 5
        app, calls = self.make()
        app._maybe_offer_update()
        self.launch_mock.assert_not_called()
        self.assertEqual(calls, [])  # and no card either: it waits for you to step away

    def test_never_while_a_timer_runs_or_is_paused(self):
        for state in (State.RUNNING, State.PAUSED):
            for mode in (Mode.FOCUS, Mode.SHORT, Mode.LONG):
                app, _ = self.make()
                app.engine.state, app.engine.mode = state, mode
                self.assertFalse(app._quiet_moment(), (state, mode))
        app, _ = self.make()
        app.engine.state = State.FINISHED  # nothing running: fine
        self.assertTrue(app._quiet_moment())

    def test_not_while_an_agent_waits_or_a_card_shows(self):
        app, _ = self.make()
        app._approval_queue.append(object())
        self.assertFalse(app._quiet_moment())
        app, _ = self.make()
        app.toast.showing = True
        self.assertFalse(app._quiet_moment())
        app, _ = self.make()
        app._approval_on_screen = lambda: True
        self.assertFalse(app._quiet_moment())

    def test_not_with_your_notes_or_chat_open(self):
        for name in ("notes_window", "chat", "diagram_window", "mindmap_window", "settings_dialog", "panel"):
            app, _ = self.make()
            setattr(app, name, Window())
            self.assertFalse(app._quiet_moment(), name)
        app, _ = self.make()
        app.notes_window = Window(visible=False)  # closed (hidden) is fine
        self.assertTrue(app._quiet_moment())

    def test_after_two_days_it_asks_like_any_update(self):
        app, calls = self.make(ready_ago=timedelta(seconds=updater.QUIET_FOR_S + 60))
        self.assertFalse(app.quiet_update_due())
        self.idle_mock.return_value = 5
        app._maybe_offer_update()
        self.launch_mock.assert_not_called()
        self.assertEqual(calls, [("card", "Pomo 1.17.1 is available")])

    def test_turned_off(self):
        app, _ = self.make()
        app.settings.quiet_updates = False
        self.assertFalse(app.quiet_update_due())

    def test_update_now_is_never_quiet(self):
        app, _ = self.make()
        app.install_update(False)  # what a button's clicked signal passes
        self.assertFalse(app.settings.quiet_updated)

    def test_back_after_a_quiet_update(self):
        app, calls = self.make()
        app.settings.update_version = app.settings.update_file = ""
        app.settings.last_version, app.settings.quiet_updated = "1.16.9", True
        app._after_update()
        self.assertFalse(app.settings.quiet_updated)
        self.assertEqual(calls, [])  # you may still be away
        app._maybe_quiet_news()
        self.assertEqual(calls, [])
        self.idle_mock.return_value = 3
        app._maybe_quiet_news()
        self.assertEqual(calls, [("card", f"Pomo updated itself to {CURRENT}")])
        app._maybe_quiet_news()
        self.assertEqual(len(calls), 1)  # once

    def test_back_with_the_timer_hidden(self):
        app, calls = self.make()
        app.settings.last_version, app.settings.quiet_updated = "1.16.9", True
        app.view.isVisible = lambda: False
        app._after_update()
        self.idle_mock.return_value = 3
        app._maybe_quiet_news()
        self.assertEqual(calls, [("windows", f"Pomo updated itself to {CURRENT}")])


if __name__ == "__main__":
    unittest.main()
