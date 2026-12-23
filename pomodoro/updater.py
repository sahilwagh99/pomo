"""Updates from GitHub Releases, one click away.

Every hour Pomo asks GitHub for its latest release. When there's a newer one, it downloads
Pomo-Setup.exe in the background and checks it against the SHA-256 GitHub publishes for it (a file
that doesn't match is never run), then offers it: "Pomo 1.6.0 is available. Update now?" One click starts
the installer silently and quits; the installer waits for Pomo to close, updates it in place (same
folder, same startup and desktop-icon choices) and starts Pomo again, even if something went wrong.

That needs the installed version in a folder you can write to. A portable copy, or an install for all
users, gets a "new version available" card with a download link instead. A copy running from source
never checks by itself.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from PySide6.QtCore import QThread, Signal

# the parts with no Qt live in releases.py, where the rescue can use them too
from .releases import (ASSET, CREATE_NEW_PROCESS_GROUP, DETACHED_PROCESS, ISSUES_PAGE, LATEST_URL,  # noqa: F401
                       MAX_BYTES, RELEASES_PAGE, REPO, Release, app_dir, checksum_of, dir_writable, file_sha256,
                       install_mode, installer_args, is_bugfix, is_newer, launch_installer, parse_version,
                       release_of, short_notes)

CHECK_EVERY_MS = 3600 * 1000  # GitHub allows 60 unsigned API calls an hour per address: one is plenty
FIRST_CHECK_MS = 3 * 60 * 1000
OFFER_AGAIN_S = 2 * 3600      # an update card that went unanswered comes back after this ("Later": tomorrow)
AWAY_S = 120                  # no keyboard or mouse for this long: you're away, so the card waits for you
MAX_TRIES = 2          # installs of one version that didn't take, before Pomo offers the download page instead
QUIET_FOR_S = 2 * 86400  # a bug fix installs itself the next time you step away, or after this, asks


# ------------------------------------------------------------------ the worker
class UpdateWorker(QThread):
    """Checks GitHub (and, if asked, downloads and verifies the installer) on a background thread."""

    checked = Signal(object)        # the newer Release, or None when Pomo is up to date
    ready = Signal(object, str)     # Release, path of the verified installer
    failed = Signal(str, bool)      # why, in a few friendly words; False when it's just being offline

    def __init__(self, current: str, folder: Path, download: bool, parent=None, transport=None):
        super().__init__(parent)
        self.current = current
        self.folder = folder
        self.download = download
        self.transport = transport

    def run(self) -> None:
        import httpx2

        headers = {"Accept": "application/vnd.github+json", "User-Agent": f"Pomo/{self.current}"}
        try:
            with httpx2.Client(timeout=httpx2.Timeout(30.0, connect=15.0), follow_redirects=True,
                               transport=self.transport) as client:
                resp = client.get(LATEST_URL, headers=headers)
                if resp.status_code == 404:  # no releases yet
                    self.checked.emit(None)
                    return
                if resp.status_code >= 400:
                    self.failed.emit(f"GitHub answered with an error ({resp.status_code}).", False)
                    return
                release = release_of(resp.json())
                if release is None or not is_newer(release.version, self.current):
                    self.checked.emit(None)
                    return
                self.checked.emit(release)
                if not self.download or not release.installer_url:
                    return
                path = self._fetch(client, release, headers)
        except (httpx2.TransportError, OSError):
            self.failed.emit("Pomo couldn't reach GitHub.", False)
            return
        except ValueError as exc:  # a bad answer, no checksum, or a file that didn't match
            self.failed.emit(str(exc), True)
            return
        if path is not None:
            self.ready.emit(release, str(path))

    def _fetch(self, client, release: Release, headers: dict) -> Path | None:
        sha = checksum_of(release.sha256)
        if not sha and release.checksum_url:
            sha = checksum_of(client.get(release.checksum_url, headers={"User-Agent": headers["User-Agent"]}).text)
        if not sha:
            raise ValueError("This release has no checksum, so Pomo won't install it by itself.")
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.folder / f"Pomo-Setup-{release.version}.exe"
        for old in self.folder.glob("Pomo-Setup-*.exe"):  # older downloads aren't needed any more
            if old != target:
                try:
                    old.unlink()
                except OSError:
                    pass
        if target.exists() and file_sha256(target) == sha:
            return target
        part = target.with_suffix(".part")
        digest, size = hashlib.sha256(), 0
        try:
            with client.stream("GET", release.installer_url, headers={"User-Agent": headers["User-Agent"]}) as resp:
                if resp.status_code >= 400:
                    raise ValueError(f"The download failed ({resp.status_code}).")
                with open(part, "wb") as fh:
                    for chunk in resp.iter_bytes():
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise ValueError("The download was far bigger than an installer should be.")
                        digest.update(chunk)
                        fh.write(chunk)
            if digest.hexdigest() != sha:
                raise ValueError("The download didn't match GitHub's checksum, so Pomo threw it away.")
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)  # gone either way: renamed, or not worth keeping
        return target
