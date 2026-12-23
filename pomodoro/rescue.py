"""When Pomo can't start, it fixes itself.

Pomo 1.16.1 and 1.16.2 stopped right at launch, and the updater lives inside the app, so they couldn't
fetch the fix: everyone had to download it by hand. The rescue wraps the whole start in main.py and
uses nothing that could be what broke: no Qt, no settings classes, only the standard library and
releases.py.

- A start that raises (like 1.16.1's) is caught here.
- A start that dies in native code takes the process with it, so it is noticed one start later: each
  start leaves a note, "starting", in the data folder, and takes it away once Pomo has run for 20
  seconds or quits. A note left by a Pomo that is gone means that start failed.

Then the rescue looks for a newer release. If there is one, it downloads it, checks its SHA-256 and
installs it quietly, and the installer opens Pomo again. If there is none, a Windows message says so
and points to crash.log. A portable copy is told where to download the fix; a Microsoft Store copy
is left to the Store; a run from source just shows the error.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

from . import APP_NAME, releases

MARKER = "starting"
SETTLED_MS = 20_000    # running this long means the start worked
MAX_TRIES = 2          # rescue installs of one version that didn't help, before Pomo stops trying it
TIMEOUT_S = 20

MB_OK, MB_YESNO, IDYES = 0x0, 0x4, 6
MB_ICONWARNING, MB_ICONINFORMATION = 0x30, 0x40
MB_SETFOREGROUND, MB_TOPMOST = 0x10000, 0x40000


def data_dir_of(given: Path | None, demo: bool = False) -> Path:
    """The data folder main.py will use (the same as config.default_data_dir, without importing it)."""
    if given is not None:
        base = Path(given)
    else:
        root = os.environ.get("APPDATA")
        base = (Path(root) if root else Path.home() / ".config") / APP_NAME
    return base / "demo" if demo else base


def alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


class StartGuard:
    """The "starting" note in the data folder: how many starts of this version failed in a row."""

    def __init__(self, data_dir: Path, version: str) -> None:
        self.path = Path(data_dir) / MARKER
        self.version = version
        self.failed = 0     # starts of this version that failed in a row, just before this one
        self.busy = False   # another Pomo is starting right now (a double click): this one isn't watched
        self.armed = False

    def _read(self) -> dict:
        try:
            note = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return note if isinstance(note, dict) else {}

    def check(self) -> int:
        """Read the note a start before this one left. Returns how many starts failed in a row."""
        note = self._read()
        if not note:
            return 0
        pid = note.get("pid") if isinstance(note.get("pid"), int) else 0
        if pid != os.getpid() and alive(pid):
            self.busy = True
            return 0
        count = note.get("failed") if isinstance(note.get("failed"), int) else 1
        self.failed = max(0, count) if note.get("version") == self.version else 0
        return self.failed

    def arm(self) -> None:
        """Leave the note for this start. Called once the data folder is settled (after the FocusOrb
        move, which only happens into a folder that doesn't exist yet)."""
        if self.busy or self.armed:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"version": self.version, "failed": self.failed + 1,
                                             "pid": os.getpid()}), encoding="utf-8")
            self.armed = True
        except OSError:
            pass

    def done(self) -> None:
        """The start worked (or Pomo quit on purpose): take the note away."""
        if not self.armed:
            return
        self.armed = False
        if self._read().get("pid") == os.getpid():
            try:
                self.path.unlink()
            except OSError:
                pass


# ------------------------------------------------------------------ what the user sees
def message(text: str, flags: int = MB_OK | MB_ICONWARNING) -> int:
    """A plain Windows message box (no Qt: it may be what's broken). Returns the button pressed."""
    if sys.platform != "win32":
        return 0
    import ctypes

    try:
        return int(ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, flags | MB_SETFOREGROUND | MB_TOPMOST))
    except (OSError, AttributeError):
        return 0


def notice(text: str) -> None:
    """A message that doesn't wait for OK: it goes when Pomo's process does."""
    threading.Thread(target=message, args=(text, MB_OK | MB_ICONINFORMATION), daemon=True,
                     name="pomo-rescue-notice").start()


def open_target(target: str) -> None:
    try:
        os.startfile(target)  # type: ignore[attr-defined]
    except (OSError, AttributeError):
        pass


def log(data_dir: Path, version: str, text: str) -> None:
    """Add to crash.log (crashlog.py may not have started yet: the start can fail before it does)."""
    try:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        with open(Path(data_dir) / "crash.log", "a", encoding="utf-8") as fh:
            fh.write(f"\n=== Pomo {version} couldn't start {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}")
            if not text.endswith("\n"):
                fh.write("\n")
    except OSError:
        pass


def no_fix_text(data_dir: Path, version: str, mode: str) -> str:
    where = ("The Microsoft Store brings the fix when it's out." if mode == "store"
             else "Pomo gets the fix by itself when it's out.")
    return (f"Pomo {version} couldn't start, and there's no fixed version yet. {where}\n\n"
            f"What went wrong is written in crash.log, in {data_dir}. Sending it to "
            f"{releases.ISSUES_PAGE} helps fix it sooner.\n\nOpen that folder now?")


def download_text(version: str) -> str:
    return (f"Pomo couldn't start, so it is installing the fixed version, {version}.\n\n"
            "It opens again by itself in a minute or two.")


def manual_text(version: str) -> str:
    return (f"Pomo couldn't start. A fixed version, {version}, is out.\n\n"
            "This copy of Pomo can't update itself. Open the download page?")


# ------------------------------------------------------------------ the fix
def _get(url: str, version: str, accept: str = "*/*"):
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{version} (rescue)", "Accept": accept})
    return urllib.request.urlopen(request, timeout=TIMEOUT_S)  # noqa: S310 - fixed https URLs


def latest(version: str) -> releases.Release | None:
    """The latest release on GitHub, or None if it can't be had."""
    try:
        with _get(releases.LATEST_URL, version, "application/vnd.github+json") as response:
            return releases.release_of(json.loads(response.read(2_000_000).decode("utf-8")))
    except Exception:  # noqa: BLE001 - offline, rate-limited, anything: there's just no fix to have
        return None


def download(release: releases.Release, folder: Path, version: str) -> Path | None:
    """The release's installer in folder, its SHA-256 checked; None if that can't be done."""
    sha = releases.checksum_of(release.sha256)
    try:
        if not sha and release.checksum_url:
            with _get(release.checksum_url, version) as response:
                sha = releases.checksum_of(response.read(10_000).decode("utf-8", "replace"))
        if not sha or not release.installer_url:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"Pomo-Setup-{release.version}.exe"
        if target.exists() and releases.file_sha256(target) == sha:
            return target
        part = target.with_suffix(".part")
        size = 0
        with _get(release.installer_url, version) as response, open(part, "wb") as out:
            for block in iter(lambda: response.read(1 << 20), b""):
                size += len(block)
                if size > releases.MAX_BYTES:
                    raise ValueError("too big")
                out.write(block)
        if releases.file_sha256(part) != sha:
            part.unlink()
            return None
        os.replace(part, target)
        return target
    except Exception:  # noqa: BLE001
        try:
            (folder / f"Pomo-Setup-{release.version}.part").unlink()
        except OSError:
            pass
        return None


class _Tries:
    """How often the rescue installed each version: one that keeps not helping isn't installed forever."""

    def __init__(self, folder: Path) -> None:
        self.path = folder / "rescue.json"

    def get(self, version: str) -> int:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        return int(data.get("tries", 0)) if isinstance(data, dict) and data.get("version") == version else 0

    def add(self, version: str) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"version": version, "tries": self.get(version) + 1}), encoding="utf-8")
        except OSError:
            pass


class _Lock:
    """One rescue at a time (two Pomos started together both fail): held while its process lives."""

    def __init__(self, folder: Path) -> None:
        self.path = folder / "rescue.lock"
        self.held = False

    def take(self) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    pid = int(self.path.read_text(encoding="utf-8").strip() or 0)
                except (OSError, ValueError):
                    pid = 0
                if alive(pid):
                    return False
                self.path.unlink()
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            self.held = True
            return True
        except OSError:
            return False

    def drop(self) -> None:
        if self.held:
            self.held = False
            try:
                self.path.unlink()
            except OSError:
                pass


def remember_update(data_dir: Path, version: str) -> None:
    """Note the version being replaced in settings.json, so the new one says "Pomo is now x.y.z"."""
    path = Path(data_dir) / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return
        data["last_version"] = version
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except (OSError, ValueError):
        pass


def recover(data_dir: Path, version: str, folder: Path | None = None, relaunch: Path | None = None) -> bool:
    """Install a newer release over this copy. True when its installer is on its way (so exit now)."""
    updates = Path(data_dir) / "updates"
    lock = _Lock(updates)
    if not lock.take():
        return True  # another Pomo is already fixing it
    try:
        release = latest(version)
        if release is None or not releases.is_newer(release.version, version):
            return False
        tries = _Tries(updates)
        if tries.get(release.version) >= MAX_TRIES:
            return False
        notice(download_text(release.version))
        installer = download(release, updates, version)
        if installer is None:
            return False
        remember_update(data_dir, version)
        tries.add(release.version)
        args = releases.installer_args(installer, folder or releases.app_dir(), updates / "install.log",
                                       relaunch if relaunch is not None else Path(sys.executable))
        if not releases.launch_installer(args):
            return False
        lock.held = False  # the lock goes with this process; the installer's Pomo may need it again
        return True
    finally:
        lock.drop()


def rescue(data_dir: Path, version: str, mode: str, tell: bool) -> bool:
    """Fix a failed start if a fix is out; else, if tell, say so. True when Pomo should exit now."""
    try:
        if mode == "installer" and recover(data_dir, version):
            return True
        if not tell:
            return False
        if mode == "manual":
            release = latest(version)
            if release is not None and releases.is_newer(release.version, version):
                if message(manual_text(release.version), MB_YESNO | MB_ICONWARNING) == IDYES:
                    open_target(release.page or releases.RELEASES_PAGE)
                return False
        if message(no_fix_text(data_dir, version, mode), MB_YESNO | MB_ICONWARNING) == IDYES:
            open_target(str(data_dir))
    except Exception:  # noqa: BLE001 - the rescue must never be what stops Pomo
        pass
    return False


def run(start, data_dir: Path, version: str, mode: str | None = None) -> int:
    """Start Pomo through start(guard), and rescue it if that fails. start arms the guard when the data
    folder is ready, and calls guard.done() once Pomo has been running for SETTLED_MS."""
    mode = mode or releases.install_mode()
    guard = StartGuard(data_dir, version)
    failed = guard.check()
    if failed and mode != "source":
        # the last start (or more) of this version died without a word: a crash in native code
        if rescue(data_dir, version, mode, tell=failed >= 2):
            return 0
    try:
        code = start(guard)
    except Exception:  # noqa: BLE001
        log(data_dir, version, traceback.format_exc())
        guard.done()  # a clear failure is handled now: the next start doesn't need to suspect one
        if mode == "source":
            raise
        return 0 if rescue(data_dir, version, mode, tell=True) else 1
    guard.done()
    return code
