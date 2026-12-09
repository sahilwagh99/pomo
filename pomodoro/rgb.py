"""Lighting sync: your RGB keyboard and mouse glow in Pomo's colors while the timer runs.

Pomo talks to OpenRGB (openrgb.org), which knows how to drive the lights of most keyboards, mice,
headsets and fans, and lets other apps ask it for colors through its SDK server (Settings in OpenRGB:
"SDK Server", Start Server). Pomo never writes to a device itself: a wrong packet can upset some
keyboards, and OpenRGB already knows each one's protocol.

What you see:
- focus: your focus color, steady; in the last minute it pulses softly, so you know the end is near
- a break: the break's color, breathing slowly
- paused: the same color, dimmed
- a session just ended: a few flashes in the next session's color, then it waits, dimmed
- not running (or the sync turned off, or Pomo quitting): each device goes back to the effect it had

Colors fade into each other. A device that can't take per-key colors ("Static" mode only) gets the color
once per change and doesn't animate: some save their mode to memory every time, and that memory
wears out.

Everything runs on a worker thread with short timeouts, so a slow or missing OpenRGB never makes the
timer stutter. When OpenRGB isn't running, Pomo looks again every few seconds.

Setting it up is Pomo's job too: "Install OpenRGB" installs it with winget (Windows' own package manager,
which checks the installer's hash), and while the sync is on Pomo starts OpenRGB with its server, tucked
away in the tray. If OpenRGB is already open without its server, Pomo leaves it alone (a second copy would
fight it over the devices) and says where to turn the server on.
"""
from __future__ import annotations

import colorsys
import logging
import math
import os
import select
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

PORT = 6742
CLIENT_VERSION = 3   # OpenRGB's SDK protocol: 3 has mode brightness and a stable layout (servers cap to theirs)
FPS = 20
RETRY_S = 8.0
LAUNCH_GRACE_S = 60.0  # OpenRGB looks for devices before its server answers: give it this long
WINGET_ID = "OpenRGB.OpenRGB"
CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008

# packet ids (OpenRGB's NetworkProtocol.h)
REQUEST_CONTROLLER_COUNT = 0
REQUEST_CONTROLLER_DATA = 1
ACK = 10
REQUEST_PROTOCOL_VERSION = 40
SET_CLIENT_NAME = 50
DEVICE_LIST_UPDATED = 100
UPDATELEDS = 1050
UPDATEMODE = 1101

COLORS_PER_LED = 1
COLORS_MODE_SPECIFIC = 2
TAKEOVER_MODES = ("direct", "custom", "static")  # what OpenRGB's own SetCustomMode looks for, in order
TAKEOVER_COLORS = (COLORS_PER_LED, COLORS_MODE_SPECIFIC)

Color = tuple[int, int, int]


# ------------------------------------------------------------------ the wire format
@dataclass
class Mode:
    name: str
    value: int
    flags: int
    speed_min: int
    speed_max: int
    brightness_min: int
    brightness_max: int
    colors_min: int
    colors_max: int
    speed: int
    brightness: int
    direction: int
    color_mode: int
    colors: list[int] = field(default_factory=list)


@dataclass
class Device:
    index: int
    name: str
    modes: list[Mode]
    active: int
    leds: int
    colors: list[int]


def pack_color(c: Color) -> int:
    r, g, b = c
    return (b << 16) | (g << 8) | r  # red in the lowest byte


def _string(text: str) -> bytes:
    raw = text.encode("utf-8") + b"\0"
    return struct.pack("<H", len(raw)) + raw


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.at = data, 0

    def take(self, fmt: str):
        size = struct.calcsize(fmt)
        if self.at + size > len(self.data):
            raise ValueError("OpenRGB sent less than a whole controller")
        values = struct.unpack_from(fmt, self.data, self.at)
        self.at += size
        return values if len(values) > 1 else values[0]

    def string(self) -> str:
        n = self.take("<H")
        raw = self.data[self.at:self.at + n]
        if len(raw) < n:
            raise ValueError("OpenRGB sent a cut-off name")
        self.at += n
        return raw.rstrip(b"\0").decode("utf-8", "replace")

    def colors(self) -> list[int]:
        n = self.take("<H")
        return list(self.take(f"<{n}I")) if n > 1 else ([self.take("<I")] if n else [])


def parse_mode(r: _Reader, version: int) -> Mode:
    name = r.string()
    value, flags, speed_min, speed_max = r.take("<iIII")
    bmin = bmax = 0
    if version >= 3:
        bmin, bmax = r.take("<II")
    colors_min, colors_max, speed = r.take("<III")
    brightness = r.take("<I") if version >= 3 else 0
    direction, color_mode = r.take("<II")
    return Mode(name, value, flags, speed_min, speed_max, bmin, bmax, colors_min, colors_max, speed, brightness,
                direction, color_mode, r.colors())


def pack_mode(m: Mode, version: int) -> bytes:
    out = _string(m.name) + struct.pack("<iIII", m.value, m.flags, m.speed_min, m.speed_max)
    if version >= 3:
        out += struct.pack("<II", m.brightness_min, m.brightness_max)
    out += struct.pack("<III", m.colors_min, m.colors_max, m.speed)
    if version >= 3:
        out += struct.pack("<I", m.brightness)
    out += struct.pack("<II", m.direction, m.color_mode)
    return out + struct.pack("<H", len(m.colors)) + b"".join(struct.pack("<I", c) for c in m.colors)


def parse_device(index: int, data: bytes, version: int) -> Device:
    r = _Reader(data)
    r.take("<I")        # data_size
    r.take("<i")        # device type
    name = r.string()
    if version >= 1:
        r.string()      # vendor
    for _ in range(4):  # description, version, serial, location
        r.string()
    count = r.take("<H")
    active = r.take("<i")
    modes = [parse_mode(r, version) for _ in range(count)]
    for _ in range(r.take("<H")):  # zones: read past them
        r.string()
        r.take("<iIII")
        matrix = r.take("<H")
        r.at += matrix
        if version >= 4:
            for _ in range(r.take("<H")):
                r.string()
                r.take("<iII")
    leds = r.take("<H")
    for _ in range(leds):
        r.string()
        r.take("<I")
    return Device(index, name, modes, active, leds, r.colors())


def mode_packet(index: int, mode: Mode, version: int) -> bytes:
    body = struct.pack("<i", index) + pack_mode(mode, version)
    return struct.pack("<I", 4 + len(body)) + body


def leds_packet(colors: list[int]) -> bytes:
    body = struct.pack("<H", len(colors)) + b"".join(struct.pack("<I", c) for c in colors)
    return struct.pack("<I", 4 + len(body)) + body


# ------------------------------------------------------------------ talking to OpenRGB
class OpenRGBClient:
    """A small blocking client for OpenRGB's SDK server. Used only on the worker thread."""

    def __init__(self, host: str = "127.0.0.1", port: int = PORT, timeout: float = 1.5):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._buffer = b""
        self.list_changed = False
        self.version = 0
        self._send(0, REQUEST_PROTOCOL_VERSION, struct.pack("<I", CLIENT_VERSION))
        try:
            self.version = min(CLIENT_VERSION, struct.unpack("<I", self._wait(REQUEST_PROTOCOL_VERSION, 1.0)[:4])[0])
        except TimeoutError:
            self.version = 0  # protocol 0 servers don't answer
        self._send(0, SET_CLIENT_NAME, b"Pomo\0")

    def close(self, linger_s: float = 0.5) -> None:
        """A graceful goodbye: closing with unread acks waiting makes Windows reset the connection, and the
        server could lose the last packets (the ones putting your own effects back) before reading them."""
        try:
            self.sock.shutdown(socket.SHUT_WR)
            until = time.monotonic() + linger_s
            while (left := until - time.monotonic()) > 0:
                ready, _, _ = select.select([self.sock], [], [], left)
                if ready and not self.sock.recv(65536):
                    break  # the server read everything and hung up too
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def _send(self, device: int, packet: int, data: bytes = b"") -> None:
        self.sock.sendall(struct.pack("<4sIII", b"ORGB", device, packet, len(data)) + data)

    def _packets(self):
        """Whole packets already in the buffer: (id, data)."""
        while len(self._buffer) >= 16:
            magic, _dev, packet, size = struct.unpack_from("<4sIII", self._buffer)
            if magic != b"ORGB":
                raise ConnectionError("OpenRGB sent something that isn't a packet")
            if len(self._buffer) < 16 + size:
                return
            data = self._buffer[16:16 + size]
            self._buffer = self._buffer[16 + size:]
            if packet == DEVICE_LIST_UPDATED:
                self.list_changed = True
            yield packet, data

    def _read_some(self, timeout: float) -> None:
        ready, _, _ = select.select([self.sock], [], [], max(0.0, timeout))
        if not ready:
            return
        chunk = self.sock.recv(65536)
        if not chunk:
            raise ConnectionError("OpenRGB closed the connection")
        self._buffer += chunk

    def _wait(self, packet: int, timeout: float = 2.0) -> bytes:
        until = time.monotonic() + timeout
        while True:
            for got, data in self._packets():
                if got == packet:
                    return data
            left = until - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"OpenRGB didn't answer packet {packet}")
            self._read_some(left)

    def drain(self) -> None:
        """Read past what the server sent on its own (acks, "the device list changed"), so nothing piles up."""
        self._read_some(0)
        for _ in self._packets():
            pass

    def devices(self) -> list[Device]:
        self._send(0, REQUEST_CONTROLLER_COUNT)
        count = struct.unpack("<I", self._wait(REQUEST_CONTROLLER_COUNT)[:4])[0]
        found = []
        for i in range(count):
            self._send(i, REQUEST_CONTROLLER_DATA, struct.pack("<I", self.version) if self.version else b"")
            found.append(parse_device(i, self._wait(REQUEST_CONTROLLER_DATA), self.version))
        self.list_changed = False
        return found

    def set_mode(self, device: int, index: int, mode: Mode) -> None:
        self._send(device, UPDATEMODE, mode_packet(index, mode, self.version))

    def set_leds(self, device: int, colors: list[int]) -> None:
        self._send(device, UPDATELEDS, leds_packet(colors))


# ------------------------------------------------------------------ what the lights should do
@dataclass(frozen=True)
class Look:
    color: Color
    effect: str = "solid"   # solid, breathe, pulse or flash
    level: float = 1.0      # 0..1, on top of the brightness setting


def vivid(hex_color: str) -> Color:
    """Pomo's pastels turned into colors an LED can show: a pastel on an LED just looks white."""
    text = hex_color.lstrip("#")
    r, g, b = (int(text[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, s, _v = colorsys.rgb_to_hsv(r, g, b)
    if s < 0.05:  # a grey: keep it a soft white
        return (255, 255, 255)
    r, g, b = colorsys.hsv_to_rgb(h, max(s, 0.85), 1.0)
    return round(r * 255), round(g * 255), round(b * 255)


def look_for(mode: str, state: str, remaining: float, theme) -> Look | None:
    """The lights for where the timer is. None: give each device back its own effect."""
    color = vivid({"focus": theme.focus, "short": theme.short, "long": theme.long}.get(mode, theme.focus))
    if state == "running":
        if mode == "focus":
            return Look(color, "pulse" if remaining <= 60 else "solid")
        return Look(color, "breathe")
    if state == "paused":
        return Look(color, "solid", 0.25)
    if state == "finished":  # the next session is loaded and waiting
        return Look(color, "flash")
    return None


def level_at(look: Look, t: float) -> float:
    """How bright the look is t seconds after it began."""
    if look.effect == "breathe":
        return look.level * (0.3 + 0.7 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 6.0)))
    if look.effect == "pulse":
        return look.level * (0.55 + 0.45 * (0.5 + 0.5 * math.cos(2 * math.pi * t / 1.6)))
    if look.effect == "flash":
        return look.level * ((1.0 if t % 0.6 < 0.3 else 0.08) if t < 1.8 else 0.35)
    return look.level


# ------------------------------------------------------------------ getting OpenRGB going
def find_openrgb() -> str:
    """Where OpenRGB.exe is: the usual install folders, what Windows knows of its installer, or PATH."""
    if sys.platform != "win32":
        return shutil.which("openrgb") or ""
    places = [Path(os.environ.get(var, "")) / "OpenRGB" / "OpenRGB.exe"
              for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432") if os.environ.get(var)]
    places.append(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "OpenRGB" / "OpenRGB.exe")
    places += [Path(folder) / "OpenRGB.exe" for folder in _installed_folders()]
    for place in places:
        if place.is_file():
            return str(place)
    return shutil.which("OpenRGB.exe") or ""


def _installed_folders() -> list[str]:
    """InstallLocation of anything called OpenRGB in Windows' list of installed programs."""
    import winreg

    found = []
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for key_path in (r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                         r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
            try:
                with winreg.OpenKey(root, key_path) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            with winreg.OpenKey(key, winreg.EnumKey(key, i)) as app:
                                name = str(winreg.QueryValueEx(app, "DisplayName")[0])
                                if name.casefold().startswith("openrgb") and "plugin" not in name.casefold():
                                    found.append(str(winreg.QueryValueEx(app, "InstallLocation")[0]))
                        except OSError:
                            continue
            except OSError:
                continue
    return [f for f in found if f]


def openrgb_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq OpenRGB.exe", "/FO", "CSV", "/NH"],
                             capture_output=True, text=True, timeout=5, creationflags=CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "openrgb.exe" in out.casefold()


def launch_openrgb(exe: str, port: int) -> bool:
    """OpenRGB with its SDK server on, minimized to the tray."""
    try:
        subprocess.Popen([exe, "--startminimized", "--server", "--server-port", str(port)],
                         cwd=str(Path(exe).parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True,
                         creationflags=DETACHED_PROCESS if sys.platform == "win32" else 0)
        return True
    except OSError:
        log.warning("couldn't start OpenRGB from %s", exe, exc_info=True)
        return False


def winget_path() -> str:
    found = shutil.which("winget")
    if found:
        return found
    alias = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "winget.exe"
    return str(alias) if alias.exists() else ""


def install_command(winget: str) -> list[str]:
    return [winget, "install", "--id", WINGET_ID, "--exact", "--source", "winget", "--silent",
            "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"]


# ------------------------------------------------------------------ the worker
@dataclass
class _Held:
    """A device Pomo has taken over: what to put back, and how to drive it."""
    device: Device
    mode_index: int
    per_led: bool
    sent: Color | None = None


class LightSync:
    """Keeps OpenRGB's devices in step with the timer. Every call returns at once; a thread does the rest."""

    def __init__(self, make_client=None, find=find_openrgb, running=openrgb_running, launch=launch_openrgb):
        self._make = make_client or OpenRGBClient
        self._find, self._running, self._launch = find, running, launch
        self._auto_start = True
        self._launched_at = -LAUNCH_GRACE_S
        self.installing = False
        self.install_error = ""
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._enabled = False
        self._look: Look | None = None
        self._look_since = 0.0
        self._brightness = 1.0
        self._address = ("127.0.0.1", PORT)
        self._stop = False
        self._reconnect = False
        self.status = "Off"

    # ------------------------------------------------------------- from the app (GUI thread)
    def configure(self, enabled: bool, host: str, port: int, brightness: int, auto_start: bool = True) -> None:
        with self._lock:
            address = (host or "127.0.0.1", int(port) or PORT)
            changed = address != self._address
            self._enabled, self._address, self._auto_start = enabled, address, auto_start
            self._brightness = max(0.05, min(1.0, brightness / 100))
            if changed:
                self._reconnect = True
        if enabled:
            self._ensure_thread()
        elif self._thread is None:
            self.status = "Off"
        self._wake.set()

    def show(self, look: Look | None) -> None:
        with self._lock:
            if look == self._look:
                return
            self._look = look
            self._look_since = time.monotonic()
        self._wake.set()

    def shutdown(self, wait_s: float = 3.0) -> None:
        """Pomo is quitting: everyone's own lighting back first, then the worker stops."""
        with self._lock:
            self._stop = True
        self._wake.set()
        if self._thread is not None:
            self._thread.join(wait_s)
            self._thread = None

    def install(self) -> bool:
        """Install OpenRGB with winget, on a thread of its own. False: there's no winget to do it with."""
        winget = winget_path()
        if not winget or self.installing:
            return bool(winget)
        self.installing, self.install_error = True, ""
        threading.Thread(target=self._install, args=(winget,), name="openrgb-install", daemon=True).start()
        return True

    def _install(self, winget: str) -> None:
        try:
            done = subprocess.run(install_command(winget), capture_output=True, text=True, errors="replace",
                                  timeout=900, creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0)
            if not self._find():
                tail = (done.stdout or done.stderr or "").strip().splitlines()
                self.install_error = tail[-1] if tail else f"winget stopped with code {done.returncode}"
        except (OSError, subprocess.SubprocessError) as exc:
            self.install_error = str(exc)
        finally:
            self.installing = False
            with self._lock:
                self._launched_at = -LAUNCH_GRACE_S  # installed: start it straight away
            self._wake.set()

    def _start_openrgb(self, host: str, port: int) -> str:
        """OpenRGB's server didn't answer: start it if that's ours to do. The status to show."""
        idle = "OpenRGB isn't running, or its SDK server is off"
        if self.installing:
            return "Installing OpenRGB (Windows may ask for permission)"
        if time.monotonic() - self._launched_at < LAUNCH_GRACE_S:
            return "Starting OpenRGB: it's looking for your devices"
        if not self._auto_start or host not in ("127.0.0.1", "localhost", "::1"):
            return idle
        exe = self._find()
        if not exe:
            return "OpenRGB isn't installed yet: click Install OpenRGB"
        if self._running():  # open without its server: a second copy would fight it over the devices
            return "OpenRGB is open, but its server is off: in OpenRGB, SDK Server > Start Server"
        if self._launch(exe, port):
            self._launched_at = time.monotonic()
            return "Starting OpenRGB: it's looking for your devices"
        return idle

    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop = False
            self._thread = threading.Thread(target=self._run, name="light-sync", daemon=True)
            self._thread.start()

    # ------------------------------------------------------------- the worker thread
    def _run(self) -> None:
        client = None
        held: list[_Held] = []
        shown: tuple[float, ...] | None = None  # the color on the devices now, mid-fade
        next_try = 0.0
        while True:
            with self._lock:
                stop, enabled, look, since = self._stop, self._enabled, self._look, self._look_since
                brightness, address = self._brightness, self._address
                reconnect, self._reconnect = self._reconnect, False
            try:
                if client is not None and (reconnect or not enabled or stop):
                    self._give_back(client, held)
                    client.close()
                    client, held, shown = None, [], None
                if stop:
                    break
                if not enabled:
                    self.status = "Off"
                    self._idle(1.0)
                    continue
                if client is None:
                    if time.monotonic() < next_try:
                        self._idle(min(1.0, next_try - time.monotonic()))
                        continue
                    try:
                        client = self._make(*address)
                    except OSError:
                        self.status = self._start_openrgb(*address)
                        next_try = time.monotonic() + (3.0 if self.status.startswith("Starting") else RETRY_S)
                        continue
                    held, shown = self._take_stock(client, []), None
                    names = ", ".join(h.device.name for h in held)
                    self.status = f"Connected: {names}" if held else "Connected, but OpenRGB lists no lights"
                elif client.list_changed:  # a device came or went: look again, keeping what to put back
                    held, shown = self._take_stock(client, held), None
                if look is None:
                    self._give_back(client, held)
                    shown = None
                    client.drain()
                    self._idle(0.5)
                    continue
                target = tuple(c * level_at(look, time.monotonic() - since) * brightness for c in look.color)
                shown = target if shown is None else tuple(s + (t - s) * 0.35 for s, t in zip(shown, target))
                frame = tuple(max(0, min(255, round(c))) for c in shown)
                steady = tuple(max(0, min(255, round(c * look.level * brightness))) for c in look.color)
                for h in held:
                    self._drive(client, h, frame, steady)
                client.drain()
                if look.effect == "solid" and all(abs(a - b) < 0.5 for a, b in zip(shown, target)):
                    self._idle(1.0)  # nothing moving: wait for the next change
                else:
                    time.sleep(1 / FPS)
            except (OSError, ValueError, ConnectionError, TimeoutError) as exc:
                log.info("lighting sync: lost OpenRGB (%s)", exc)
                if client is not None:
                    client.close()
                client, held, shown = None, [], None
                self.status = "Lost OpenRGB: trying again"
                next_try = time.monotonic() + RETRY_S
        if client is not None:
            client.close()
        self.status = "Off"

    def _idle(self, seconds: float) -> None:
        self._wake.wait(max(0.0, seconds))
        self._wake.clear()

    @staticmethod
    def _take_stock(client, before: list[_Held]) -> list[_Held]:
        """The devices Pomo can light. One Pomo already lit keeps the effect it had before Pomo came."""
        earlier = {h.device.name: h for h in before if h.sent is not None}
        held = []
        for device in client.devices():
            if device.leds == 0 or not device.modes:
                continue
            pick = None
            for wanted in TAKEOVER_MODES:
                for i, mode in enumerate(device.modes):
                    if mode.name.strip().lower() == wanted and mode.color_mode in TAKEOVER_COLORS:
                        pick = (i, mode.color_mode == COLORS_PER_LED)
                        break
                if pick:
                    break
            if pick is None:
                continue
            if device.name in earlier:  # still showing Pomo's color: what to put back is what it had before
                old = earlier[device.name].device
                device = Device(device.index, device.name, old.modes, old.active, device.leds, old.colors)
            held.append(_Held(device, pick[0], pick[1]))
        return held

    @staticmethod
    def _drive(client, h: _Held, frame: Color, steady: Color) -> None:
        if h.per_led:
            if h.sent is None:
                client.set_mode(h.device.index, h.mode_index, h.device.modes[h.mode_index])
            if frame != h.sent:
                client.set_leds(h.device.index, [pack_color(frame)] * h.device.leds)
                h.sent = frame
        elif steady != h.sent:  # a "Static" device: one write per change, no animation
            mode = h.device.modes[h.mode_index]
            count = max(1, mode.colors_min, len(mode.colors))
            static = Mode(**{**mode.__dict__, "colors": [pack_color(steady)] * count})
            client.set_mode(h.device.index, h.mode_index, static)
            h.sent = steady

    @staticmethod
    def _give_back(client, held: list[_Held]) -> None:
        """Each device's own effect back, as it was when Pomo found it."""
        for h in held:
            if h.sent is None:
                continue
            d = h.device
            if 0 <= d.active < len(d.modes):
                client.set_mode(d.index, d.active, d.modes[d.active])
                if d.modes[d.active].color_mode == COLORS_PER_LED and d.colors:
                    client.set_leds(d.index, d.colors)
            h.sent = None
