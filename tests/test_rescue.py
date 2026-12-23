"""The rescue: when Pomo can't start, it gets the fixed version by itself, or says there's none yet."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pomodoro import rescue, releases

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = b"MZ pretend installer " * 100
SHA = hashlib.sha256(INSTALLER).hexdigest()
DEAD_PID = 0x7FFFFFF0  # no process has this id


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def release_json(version="1.17.1", digest=True, checksum_file=False):
    asset = {"name": releases.ASSET, "browser_download_url": "https://example.invalid/Pomo-Setup.exe",
             "size": len(INSTALLER)}
    if digest:
        asset["digest"] = f"sha256:{SHA}"
    assets = [asset]
    if checksum_file:
        assets.append({"name": releases.ASSET + ".sha256",
                       "browser_download_url": "https://example.invalid/Pomo-Setup.exe.sha256"})
    return {"tag_name": f"v{version}", "html_url": "https://example.invalid/release", "body": "- fixes",
            "assets": assets}


class Net:
    """A pretend GitHub: what each URL answers, and which were asked for."""

    def __init__(self, latest=None, installer=INSTALLER, checksum=f"{SHA}  Pomo-Setup.exe\n"):
        self.answers = {releases.LATEST_URL: json.dumps(latest).encode() if latest is not None else None,
                        "https://example.invalid/Pomo-Setup.exe": installer,
                        "https://example.invalid/Pomo-Setup.exe.sha256": checksum.encode()}
        self.asked = []

    def __call__(self, url, version, accept="*/*"):
        self.asked.append(url)
        body = self.answers.get(url)
        if body is None:
            raise OSError("offline")
        return _Response(body)


class TempDir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "Pomo"
        self.app = Path(tmp.name) / "app"
        # nothing here may show a window, open a page or start a program
        for name, value in (("message", 0), ("open_target", None), ("notice", None)):
            patcher = mock.patch.object(rescue, name, return_value=value)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(releases, "launch_installer", return_value=True)
        self.launch = patcher.start()
        self.addCleanup(patcher.stop)

    def marker(self, **note):
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / rescue.MARKER).write_text(json.dumps(note), encoding="utf-8")


class VersionTests(unittest.TestCase):
    def test_a_bug_fix_keeps_the_first_two_numbers(self):
        self.assertTrue(releases.is_bugfix("1.16.5", "1.16.4"))
        self.assertTrue(releases.is_bugfix("v1.16.4.1", "1.16.4"))
        self.assertFalse(releases.is_bugfix("1.17.0", "1.16.4"))
        self.assertFalse(releases.is_bugfix("2.0.0", "1.16.4"))
        self.assertFalse(releases.is_bugfix("1.16.4", "1.16.4"))
        self.assertFalse(releases.is_bugfix("1.16.3", "1.16.4"))
        self.assertFalse(releases.is_bugfix("nightly", "1.16.4"))

    def test_a_checksum_file(self):
        self.assertEqual(releases.checksum_of(f"{SHA.upper()}  Pomo-Setup.exe"), SHA)
        self.assertEqual(releases.checksum_of("not a checksum"), "")
        self.assertEqual(releases.checksum_of(""), "")


class DataDirTests(unittest.TestCase):
    def test_the_same_folder_as_the_settings(self):
        from pomodoro import config

        self.assertEqual(rescue.data_dir_of(None), config.default_data_dir())
        self.assertEqual(rescue.data_dir_of(None, demo=True), config.default_data_dir() / "demo")
        self.assertEqual(rescue.data_dir_of(Path("X:/elsewhere")), Path("X:/elsewhere"))


class StartGuardTests(TempDir):
    def test_a_start_that_works_leaves_nothing(self):
        guard = rescue.StartGuard(self.dir, "1.17.0")
        self.assertEqual(guard.check(), 0)
        guard.arm()
        note = json.loads((self.dir / rescue.MARKER).read_text(encoding="utf-8"))
        self.assertEqual(note, {"version": "1.17.0", "failed": 1, "pid": os.getpid()})
        guard.done()
        self.assertFalse((self.dir / rescue.MARKER).exists())

    def test_a_note_left_behind_is_a_failed_start(self):
        self.marker(version="1.17.0", failed=1, pid=DEAD_PID)
        guard = rescue.StartGuard(self.dir, "1.17.0")
        self.assertEqual(guard.check(), 1)
        guard.arm()
        self.assertEqual(json.loads((self.dir / rescue.MARKER).read_text(encoding="utf-8"))["failed"], 2)

    def test_a_new_version_starts_afresh(self):
        self.marker(version="1.16.4", failed=3, pid=DEAD_PID)
        self.assertEqual(rescue.StartGuard(self.dir, "1.17.0").check(), 0)

    def test_a_pomo_still_starting_isnt_a_failure(self):
        self.marker(version="1.17.0", failed=1, pid=DEAD_PID)
        with mock.patch.object(rescue, "alive", return_value=True):  # a double click: the first is still starting
            guard = rescue.StartGuard(self.dir, "1.17.0")
            self.assertEqual(guard.check(), 0)
            self.assertTrue(guard.busy)
            guard.arm()
            guard.done()
        self.assertEqual(json.loads((self.dir / rescue.MARKER).read_text(encoding="utf-8"))["pid"], DEAD_PID)

    def test_a_garbled_note(self):
        self.dir.mkdir(parents=True)
        (self.dir / rescue.MARKER).write_text("{nope", encoding="utf-8")
        self.assertEqual(rescue.StartGuard(self.dir, "1.17.0").check(), 0)

    def test_alive(self):
        self.assertTrue(rescue.alive(os.getpid()))
        self.assertFalse(rescue.alive(DEAD_PID))
        self.assertFalse(rescue.alive(0))


class RecoverTests(TempDir):
    def recover(self, net):
        with mock.patch.object(rescue, "_get", net):
            return rescue.recover(self.dir, "1.17.0", folder=self.app, relaunch=self.app / "Pomo.exe")

    def test_a_fix_is_downloaded_checked_and_installed(self):
        self.dir.mkdir(parents=True)
        (self.dir / "settings.json").write_text(json.dumps({"theme": "peach", "last_version": "1.17.0"}),
                                                encoding="utf-8")
        self.assertTrue(self.recover(Net(release_json())))
        installer = self.dir / "updates" / "Pomo-Setup-1.17.1.exe"
        self.assertEqual(installer.read_bytes(), INSTALLER)
        args = self.launch.call_args.args[0]
        self.assertEqual(args, releases.installer_args(installer, self.app, self.dir / "updates" / "install.log",
                                                       self.app / "Pomo.exe"))
        self.assertIn("/VERYSILENT", args)
        self.assertIn(f"/RELAUNCH={self.app / 'Pomo.exe'}", args)
        self.notice.assert_called_once_with(rescue.download_text("1.17.1"))
        settings = json.loads((self.dir / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings, {"theme": "peach", "last_version": "1.17.0"})  # so 1.17.1 says "Pomo is now"

    def test_the_checksum_file_when_github_gives_no_digest(self):
        net = Net(release_json(digest=False, checksum_file=True))
        self.assertTrue(self.recover(net))
        self.assertIn("https://example.invalid/Pomo-Setup.exe.sha256", net.asked)

    def test_a_download_that_doesnt_match_is_never_run(self):
        self.assertFalse(self.recover(Net(release_json(), installer=b"something else")))
        self.launch.assert_not_called()
        self.assertEqual(list((self.dir / "updates").glob("*.exe")), [])
        self.assertEqual(list((self.dir / "updates").glob("*.part")), [])

    def test_no_checksum_no_install(self):
        self.assertFalse(self.recover(Net(release_json(digest=False))))
        self.launch.assert_not_called()

    def test_nothing_newer(self):
        self.assertFalse(self.recover(Net(release_json("1.17.0"))))
        self.assertFalse(self.recover(Net(release_json("1.16.4"))))
        self.launch.assert_not_called()
        self.notice.assert_not_called()

    def test_offline(self):
        self.assertFalse(self.recover(Net(None)))
        self.launch.assert_not_called()

    def test_a_fix_that_doesnt_take_isnt_installed_forever(self):
        for _ in range(rescue.MAX_TRIES):
            self.assertTrue(self.recover(Net(release_json())))
            (self.dir / "updates" / "rescue.lock").unlink()  # the fixed Pomo is a new process
        self.assertFalse(self.recover(Net(release_json())))
        self.assertEqual(self.launch.call_count, rescue.MAX_TRIES)

    def test_one_rescue_at_a_time(self):
        lock = self.dir / "updates" / "rescue.lock"
        lock.parent.mkdir(parents=True)
        lock.write_text(str(os.getpid()), encoding="utf-8")  # a live Pomo is fixing it already
        net = Net(release_json())
        self.assertTrue(self.recover(net))
        self.assertEqual(net.asked, [])
        lock.write_text(str(DEAD_PID), encoding="utf-8")  # one that's gone doesn't count
        self.assertTrue(self.recover(net))
        self.launch.assert_called_once()

    def test_the_lock_goes_when_there_is_no_fix(self):
        self.recover(Net(None))
        self.assertFalse((self.dir / "updates" / "rescue.lock").exists())


class RescueTests(TempDir):
    def test_no_fix_yet_says_so_and_points_to_crash_log(self):
        self.message.return_value = rescue.IDYES
        with mock.patch.object(rescue, "_get", Net(release_json("1.17.0"))):
            self.assertFalse(rescue.rescue(self.dir, "1.17.0", "installer", tell=True))
        text = self.message.call_args.args[0]
        self.assertIn("crash.log", text)
        self.assertIn(str(self.dir), text)
        self.assertIn("no fixed version yet", text)
        self.open_target.assert_called_once_with(str(self.dir))

    def test_quiet_when_not_asked_to_tell(self):
        with mock.patch.object(rescue, "_get", Net(None)):
            self.assertFalse(rescue.rescue(self.dir, "1.17.0", "installer", tell=False))
        self.message.assert_not_called()

    def test_a_portable_copy_is_shown_the_download(self):
        self.message.return_value = rescue.IDYES
        with mock.patch.object(rescue, "_get", Net(release_json())):
            self.assertFalse(rescue.rescue(self.dir, "1.17.0", "manual", tell=True))
        self.assertEqual(self.message.call_args.args[0], rescue.manual_text("1.17.1"))
        self.open_target.assert_called_once_with("https://example.invalid/release")
        self.launch.assert_not_called()

    def test_a_store_copy_never_downloads(self):
        net = Net(release_json())
        with mock.patch.object(rescue, "_get", net):
            rescue.rescue(self.dir, "1.17.0", "store", tell=True)
        self.assertEqual(net.asked, [])
        self.assertIn("Microsoft Store", self.message.call_args.args[0])

    def test_the_rescue_never_raises(self):
        with mock.patch.object(rescue, "recover", side_effect=RuntimeError("boom")):
            self.assertFalse(rescue.rescue(self.dir, "1.17.0", "installer", tell=True))


class RunTests(TempDir):
    def run_with(self, start, mode="installer", fixed=False):
        with mock.patch.object(rescue, "rescue", return_value=fixed) as rescued:
            code = rescue.run(start, self.dir, "1.17.0", mode=mode)
        return code, rescued

    def test_a_good_start(self):
        def start(guard):
            guard.arm()
            return 0

        code, rescued = self.run_with(start)
        self.assertEqual(code, 0)
        rescued.assert_not_called()
        self.assertFalse((self.dir / rescue.MARKER).exists())

    def test_an_error_at_start_is_logged_and_rescued(self):
        def start(guard):
            guard.arm()
            raise AttributeError("'PomoApp' object has no attribute '_agent_connections'")

        code, rescued = self.run_with(start)
        self.assertEqual(code, 1)
        rescued.assert_called_once_with(self.dir, "1.17.0", "installer", tell=True)
        log = (self.dir / "crash.log").read_text(encoding="utf-8")
        self.assertIn("=== Pomo 1.17.0 couldn't start", log)
        self.assertIn("AttributeError: 'PomoApp' object has no attribute '_agent_connections'", log)
        self.assertFalse((self.dir / rescue.MARKER).exists())  # handled now: the next start isn't suspicious

    def test_an_error_with_the_fix_on_its_way(self):
        code, _ = self.run_with(mock.Mock(side_effect=ValueError("broken")), fixed=True)
        self.assertEqual(code, 0)

    def test_from_source_the_error_shows(self):
        with self.assertRaises(ValueError):
            self.run_with(mock.Mock(side_effect=ValueError("broken")), mode="source")
        self.assertIn("ValueError: broken", (self.dir / "crash.log").read_text(encoding="utf-8"))

    def test_a_crash_last_time_looks_for_a_fix_first(self):
        self.marker(version="1.17.0", failed=1, pid=DEAD_PID)
        start = mock.Mock(return_value=0)
        code, rescued = self.run_with(start, fixed=True)
        self.assertEqual(code, 0)
        rescued.assert_called_once_with(self.dir, "1.17.0", "installer", tell=False)
        start.assert_not_called()  # the installer opens the fixed Pomo

    def test_no_fix_after_one_crash_starts_quietly(self):
        self.marker(version="1.17.0", failed=1, pid=DEAD_PID)
        start = mock.Mock(return_value=0)
        code, rescued = self.run_with(start)
        rescued.assert_called_once_with(self.dir, "1.17.0", "installer", tell=False)
        start.assert_called_once()

    def test_two_crashes_in_a_row_are_told(self):
        self.marker(version="1.17.0", failed=2, pid=DEAD_PID)
        _, rescued = self.run_with(mock.Mock(return_value=0))
        rescued.assert_called_once_with(self.dir, "1.17.0", "installer", tell=True)

    def test_from_source_a_crash_last_time_is_left_alone(self):
        self.marker(version="1.17.0", failed=2, pid=DEAD_PID)
        _, rescued = self.run_with(mock.Mock(return_value=0), mode="source")
        rescued.assert_not_called()


SCRIPT = r"""
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import main
from pomodoro import app, winutil
winutil.hold_running_mutex = lambda: 0
winutil.set_app_user_model_id = lambda: None
class Broken:
    def __init__(self, *args, **kwargs):
        raise AttributeError("'PomoApp' object has no attribute '_agent_connections'")
app.PomoApp = Broken
sys.argv = ["Pomo", "--data-dir", sys.argv[2]]
sys.exit(main.main())
"""


class MainTests(unittest.TestCase):
    def test_a_start_that_fails_leaves_its_error_in_crash_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "Pomo"
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
            result = subprocess.run([sys.executable, "-c", SCRIPT, str(ROOT), str(data)], env=env,
                                    capture_output=True, text=True, timeout=120)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("_agent_connections", result.stderr)  # from source, the error still shows
            log = (data / "crash.log").read_text(encoding="utf-8")
            self.assertIn("couldn't start", log)
            self.assertIn("AttributeError: 'PomoApp' object has no attribute '_agent_connections'", log)
            self.assertFalse((data / rescue.MARKER).exists())


if __name__ == "__main__":
    unittest.main()
