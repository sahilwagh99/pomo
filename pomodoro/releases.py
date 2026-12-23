"""Pomo's releases on GitHub: versions, the latest release, and running its installer.

Only the standard library (and winutil, which is too), never Qt or the rest of Pomo: the rescue
(rescue.py) uses this when Pomo can't start, and whatever broke Pomo mustn't break the way to fix it.
The everyday updater (updater.py) builds on it too.
"""
from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from . import winutil

REPO = "sahilwagh99/pomo"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
ISSUES_PAGE = f"https://github.com/{REPO}/issues"
ASSET = "Pomo-Setup.exe"
MAX_BYTES = 300_000_000
DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP = 0x8, 0x200


def parse_version(text) -> tuple[int, ...] | None:
    """'v1.5.0' -> (1, 5, 0); None for anything else (say, a pre-release tag)."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", str(text or "").strip())
    return tuple(int(part) for part in match.group(1).split(".")) if match else None


def _padded(new: tuple[int, ...], old: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    width = max(len(new), len(old), 3)
    return new + (0,) * (width - len(new)), old + (0,) * (width - len(old))


def is_newer(candidate, current) -> bool:
    new, old = parse_version(candidate), parse_version(current)
    if new is None or old is None:
        return False
    new, old = _padded(new, old)
    return new > old


def is_bugfix(candidate, current) -> bool:
    """A newer release with the same first two numbers (1.16.3 after 1.16.2): fixes, no new features."""
    new, old = parse_version(candidate), parse_version(current)
    if new is None or old is None:
        return False
    new, old = _padded(new, old)
    return new[:2] == old[:2] and new > old


@dataclass(frozen=True)
class Release:
    version: str          # "1.5.1"
    page: str             # the release's web page (what's new)
    notes: str            # a few lines of the release notes
    installer_url: str    # "" if the release has no installer
    size: int = 0
    sha256: str = ""      # from GitHub's asset digest, if it gives one
    checksum_url: str = ""  # else a Pomo-Setup.exe.sha256 asset next to it


def short_notes(body: str, lines: int = 3) -> str:
    """The first few bullets of the release notes, without markdown marks."""
    out = []
    for raw in str(body or "").splitlines():
        line = raw.strip().lstrip("-*•").strip()
        if not line or line.startswith("#") or line.lower().startswith("full changelog"):
            continue
        out.append(re.sub(r"[*_`]", "", line))
        if len(out) >= lines:
            break
    return "\n".join(out)


def release_of(data) -> Release | None:
    """A Release from GitHub's /releases/latest answer, or None if it isn't a usable one."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "")
    version = parse_version(tag)
    if version is None:
        return None
    installer, checksum = {}, ""
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        if asset.get("name") == ASSET:
            installer = asset
        elif asset.get("name") == ASSET + ".sha256":
            checksum = str(asset.get("browser_download_url") or "")
    digest = str(installer.get("digest") or "")
    sha = digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else ""
    return Release(".".join(map(str, version)), str(data.get("html_url") or RELEASES_PAGE),
                   short_notes(str(data.get("body") or "")), str(installer.get("browser_download_url") or ""),
                   int(installer.get("size") or 0), sha, checksum)


def checksum_of(text: str) -> str:
    """The SHA-256 in a Pomo-Setup.exe.sha256 file ('' if it doesn't hold one)."""
    sha = (str(text or "").split() or [""])[0].lower()
    return sha if re.fullmatch(r"[0-9a-f]{64}", sha) else ""


# ------------------------------------------------------------------ this copy
def app_dir() -> Path:
    return Path(sys.executable).resolve().parent


def dir_writable(folder: Path) -> bool:
    probe = folder / ".pomo-write-test"
    try:
        probe.write_bytes(b"")
        probe.unlink()
        return True
    except OSError:
        return False


def install_mode(frozen: bool | None = None, folder: Path | None = None, packaged: bool | None = None) -> str:
    """'installer' (updates itself), 'manual' (portable or all-users: tell the user), 'store' (the Microsoft
    Store updates it, so Pomo never looks at GitHub) or 'source' (a dev run)."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if not frozen:
        return "source"
    if winutil.is_packaged() if packaged is None else packaged:
        return "store"
    folder = folder or app_dir()
    if (folder / "unins000.exe").exists() and dir_writable(folder):
        return "installer"
    return "manual"


def installer_args(installer: Path, folder: Path, log: Path, relaunch: Path | None) -> list[str]:
    """The silent update: same folder, startup and desktop-icon choices left as they are, Pomo started again."""
    args = [str(installer), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/UPDATE=1",
            f"/DIR={folder}", "/MERGETASKS=!autostart,!desktopicon", f"/LOG={log}"]
    if relaunch is not None:
        args.append(f"/RELAUNCH={relaunch}")
    return args


def launch_installer(args: list[str]) -> bool:
    import subprocess

    try:
        subprocess.Popen(args, creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP, close_fds=True)
        return True
    except OSError:
        return False


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()
