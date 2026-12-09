"""Lighting sync: OpenRGB's wire format, the worker that drives the lights, and what each timer state looks like.

The fake server below builds its packets by hand from OpenRGB's SDK documentation (protocol 3), so the
client's parser is checked against an independent encoding, not against itself. No real device is touched.
"""
import socket
import struct
import threading
import time
import unittest

from pomodoro import rgb
from pomodoro.theme import theme_for


def _s(text: str) -> bytes:
    raw = text.encode() + b"\0"
    return struct.pack("<H", len(raw)) + raw


def _mode(name: str, color_mode: int, colors=()) -> bytes:
    return (_s(name) + struct.pack("<iIII", 7, 0x30, 1, 9) + struct.pack("<II", 0, 100)
            + struct.pack("<III", len(colors), len(colors), 4) + struct.pack("<I", 80)
            + struct.pack("<II", 0, color_mode) + struct.pack("<H", len(colors))
            + b"".join(struct.pack("<I", c) for c in colors))


def _device(name: str, modes: list[bytes], active: int, leds: int) -> bytes:
    body = struct.pack("<i", 5) + _s(name) + _s("Maker") + _s("A device") + _s("1.0") + _s("SN1") + _s("HID: 1")
    body += struct.pack("<H", len(modes)) + struct.pack("<i", active) + b"".join(modes)
    body += struct.pack("<H", 1) + _s("Keys") + struct.pack("<iIII", 2, leds, leds, leds)
    body += struct.pack("<H", 8 + 4 * leds) + struct.pack("<II", 1, leds) + struct.pack(f"<{leds}I", *range(leds))
    body += struct.pack("<H", leds) + b"".join(_s(f"Key {i}") + struct.pack("<I", i) for i in range(leds))
    body += struct.pack("<H", leds) + struct.pack(f"<{leds}I", *([0x00FF00] * leds))
    return struct.pack("<I", 4 + len(body)) + body


KEYBOARD = _device("Fizz keyboard", [_mode("Rainbow Wave", 0), _mode("Direct", 1), _mode("Static", 2, [0xFF])],
                   active=0, leds=4)
MOUSE = _device("Mouse", [_mode("Breathing", 2, [0x00FF]), _mode("Static", 2, [0x0000FF])], active=0, leds=2)


class FakeOpenRGB:
    """Just enough of OpenRGB's SDK server: answers questions, and notes every mode and color it's sent."""

    def __init__(self, devices, version=5):
        self.devices, self.version = devices, version
        self.got: list[tuple[int, int, bytes]] = []
        self.asked_version: list[bytes] = []
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self._conn = None
        threading.Thread(target=self._serve, daemon=True).start()

    def _send(self, conn, dev, pkt, data=b""):
        conn.sendall(struct.pack("<4sIII", b"ORGB", dev, pkt, len(data)) + data)

    def _read(self, conn, n):
        data = b""
        while len(data) < n:
            chunk = conn.recv(n - len(data))
            if not chunk:
                raise ConnectionError
            data += chunk
        return data

    def _serve(self):
        try:
            conn, _ = self.server.accept()
            self._conn = conn
            while True:
                magic, dev, pkt, size = struct.unpack("<4sIII", self._read(conn, 16))
                assert magic == b"ORGB"
                data = self._read(conn, size)
                if pkt == rgb.REQUEST_PROTOCOL_VERSION:
                    self._send(conn, 0, rgb.ACK, struct.pack("<II", pkt, 0))  # unasked-for: must be skipped
                    self._send(conn, 0, pkt, struct.pack("<I", self.version))
                elif pkt == rgb.REQUEST_CONTROLLER_COUNT:
                    self._send(conn, 0, pkt, struct.pack("<I", len(self.devices)))
                elif pkt == rgb.REQUEST_CONTROLLER_DATA:
                    self.asked_version.append(data)
                    self._send(conn, dev, pkt, self.devices[dev])
                elif pkt in (rgb.UPDATEMODE, rgb.UPDATELEDS):
                    self.got.append((dev, pkt, data))
                    self._send(conn, dev, rgb.ACK, struct.pack("<II", pkt, 0))
        except (ConnectionError, OSError):
            pass

    def close(self):
        for s in (self._conn, self.server):
            if s is not None:
                s.close()

    # what it was told
    def modes(self, dev):
        out = []
        for d, pkt, data in list(self.got):
            if d == dev and pkt == rgb.UPDATEMODE:
                size, index = struct.unpack_from("<Ii", data)
                assert size == len(data)
                mode = rgb.parse_mode(rgb._Reader(data[8:]), 3)
                out.append((index, mode))
        return out

    def leds(self, dev):
        out = []
        for d, pkt, data in list(self.got):
            if d == dev and pkt == rgb.UPDATELEDS:
                size, n = struct.unpack_from("<IH", data)
                assert size == len(data)
                out.append(list(struct.unpack_from(f"<{n}I", data, 6)))
        return out


def _offline_sync() -> rgb.LightSync:
    """A LightSync that never looks for, or starts, a real OpenRGB."""
    return rgb.LightSync(find=lambda: "", running=lambda: False, launch=lambda *a: False)


def _until(check, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


class WireTests(unittest.TestCase):
    def test_it_reads_openrgbs_devices(self):
        server = FakeOpenRGB([KEYBOARD, MOUSE])
        client = rgb.OpenRGBClient("127.0.0.1", server.port)
        try:
            self.assertEqual(client.version, 3)  # the server speaks 5: both settle on 3
            devices = client.devices()
            self.assertEqual(server.asked_version, [struct.pack("<I", 3)] * 2)
            kb, mouse = devices
            self.assertEqual((kb.name, kb.leds, kb.active), ("Fizz keyboard", 4, 0))
            self.assertEqual([m.name for m in kb.modes], ["Rainbow Wave", "Direct", "Static"])
            self.assertEqual((kb.modes[1].color_mode, kb.modes[2].colors), (1, [0xFF]))
            self.assertEqual((kb.modes[0].brightness, kb.modes[0].flags), (80, 0x30))
            self.assertEqual(kb.colors, [0x00FF00] * 4)
            self.assertEqual((mouse.name, mouse.leds), ("Mouse", 2))
        finally:
            client.close()
            server.close()

    def test_a_mode_goes_back_out_exactly_as_it_came(self):
        raw = _mode("Static", 2, [0xFF, 0x00FF00])
        mode = rgb.parse_mode(rgb._Reader(raw), 3)
        self.assertEqual(rgb.pack_mode(mode, 3), raw)

    def test_red_is_the_lowest_byte(self):
        self.assertEqual(rgb.pack_color((0x11, 0x22, 0x33)), 0x332211)


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.server = FakeOpenRGB([KEYBOARD, MOUSE])
        self.sync = _offline_sync()

    def tearDown(self):
        self.sync.shutdown()
        self.server.close()

    def test_it_lights_up_and_gives_your_effects_back(self):
        self.sync.configure(True, "127.0.0.1", self.server.port, 100)
        self.sync.show(rgb.Look((255, 0, 0)))
        red = rgb.pack_color((255, 0, 0))
        self.assertTrue(_until(lambda: [red] * 4 in self.server.leds(0)))
        self.assertTrue(self.sync.status.startswith("Connected: Fizz keyboard, Mouse"))
        self.assertEqual(self.server.modes(0)[0][0], 1)  # the keyboard switched to Direct
        # the mouse has no Direct mode: its Static mode gets the color, and never an animation
        self.assertTrue(_until(lambda: any(m.colors == [red] for _i, m in self.server.modes(1))))
        self.assertEqual(self.server.leds(1), [])
        self.assertEqual(self.server.modes(1)[0][0], 1)

        self.sync.show(None)  # the timer stopped: everyone's own effect back
        self.assertTrue(_until(lambda: self.server.modes(0)[-1][0] == 0 and self.server.modes(1)[-1][0] == 0))
        index, mode = self.server.modes(0)[-1]
        self.assertEqual(mode.name, "Rainbow Wave")
        self.assertEqual(rgb.pack_mode(mode, 3), _mode("Rainbow Wave", 0))
        self.assertEqual(self.server.modes(1)[-1][1].colors, [0x00FF])  # the mouse's own breathing color

    def test_turning_it_off_gives_them_back_too(self):
        self.sync.configure(True, "127.0.0.1", self.server.port, 50)
        self.sync.show(rgb.Look((200, 100, 0)))
        half = rgb.pack_color((100, 50, 0))
        self.assertTrue(_until(lambda: [half] * 4 in self.server.leds(0)))  # brightness 50%
        self.sync.configure(False, "127.0.0.1", self.server.port, 50)
        self.assertTrue(_until(lambda: self.server.modes(0)[-1][0] == 0))
        self.assertTrue(_until(lambda: self.sync.status == "Off"))

    def test_quitting_gives_them_back(self):
        self.sync.configure(True, "127.0.0.1", self.server.port, 100)
        self.sync.show(rgb.Look((0, 0, 255), "breathe"))
        self.assertTrue(_until(lambda: len(self.server.leds(0)) > 3))  # breathing: many frames
        self.sync.shutdown()
        self.assertTrue(_until(lambda: self.server.modes(0)[-1][0] == 0))


class NoServerTests(unittest.TestCase):
    def test_without_openrgb_it_says_so_and_waits(self):
        spare = socket.socket()
        spare.bind(("127.0.0.1", 0))
        port = spare.getsockname()[1]
        spare.close()  # nothing listens here
        sync = _offline_sync()
        sync.configure(True, "127.0.0.1", port, 100, auto_start=False)
        sync.show(rgb.Look((255, 0, 0)))
        self.assertTrue(_until(lambda: "isn't running" in sync.status))
        started = time.monotonic()
        sync.shutdown()
        self.assertLess(time.monotonic() - started, 2.5)


def _free_port() -> int:
    spare = socket.socket()
    spare.bind(("127.0.0.1", 0))
    port = spare.getsockname()[1]
    spare.close()
    return port


class StartingOpenRGBTests(unittest.TestCase):
    """Nothing real is started or installed here: finding, checking and launching are stand-ins."""

    def _sync(self, exe="C:/OpenRGB/OpenRGB.exe", running=False):
        self.launched = []
        sync = rgb.LightSync(find=lambda: exe, running=lambda: running,
                             launch=lambda path, port: self.launched.append((path, port)) or True)
        self.addCleanup(sync.shutdown)
        return sync

    def test_it_starts_openrgb_with_its_server(self):
        sync = self._sync()
        port = _free_port()
        sync.configure(True, "127.0.0.1", port, 100)
        self.assertTrue(_until(lambda: self.launched == [("C:/OpenRGB/OpenRGB.exe", port)]))
        self.assertTrue(_until(lambda: sync.status.startswith("Starting OpenRGB")))
        time.sleep(0.3)
        self.assertEqual(len(self.launched), 1)  # once: it's given time to find the devices

    def test_an_open_openrgb_is_left_alone(self):
        sync = self._sync(running=True)
        sync.configure(True, "127.0.0.1", _free_port(), 100)
        self.assertTrue(_until(lambda: "server is off" in sync.status))
        self.assertEqual(self.launched, [])

    def test_not_installed_or_not_asked_to(self):
        sync = self._sync(exe="")
        sync.configure(True, "127.0.0.1", _free_port(), 100)
        self.assertTrue(_until(lambda: "isn't installed" in sync.status))
        other = self._sync()
        other.configure(True, "127.0.0.1", _free_port(), 100, auto_start=False)
        self.assertTrue(_until(lambda: "isn't running" in other.status))
        remote = self._sync()
        remote.configure(True, "127.0.0.2", _free_port(), 100)  # another PC's OpenRGB: not ours to start
        self.assertTrue(_until(lambda: "isn't running" in remote.status, 5))
        self.assertEqual(self.launched, [])

    def test_the_install_command(self):
        command = rgb.install_command("winget.exe")
        self.assertEqual(command[:4], ["winget.exe", "install", "--id", "OpenRGB.OpenRGB"])
        for flag in ("--exact", "--silent", "--accept-package-agreements", "--disable-interactivity"):
            self.assertIn(flag, command)


class LookTests(unittest.TestCase):
    def test_pastels_become_colors_an_led_can_show(self):
        r, g, b = rgb.vivid("#95c283")  # Matcha's soft green
        self.assertEqual(max(r, g, b), g)
        self.assertGreater(g, 240)
        self.assertLess(min(r, b), 60)
        self.assertEqual(rgb.vivid("#808080"), (255, 255, 255))

    def test_each_timer_state(self):
        theme = theme_for("light")
        self.assertIsNone(rgb.look_for("focus", "idle", 1500, theme))
        focus = rgb.look_for("focus", "running", 1500, theme)
        self.assertEqual((focus.color, focus.effect), (rgb.vivid(theme.focus), "solid"))
        self.assertEqual(rgb.look_for("focus", "running", 30, theme).effect, "pulse")
        self.assertEqual(rgb.look_for("short", "running", 200, theme).color, rgb.vivid(theme.short))
        self.assertEqual(rgb.look_for("long", "running", 200, theme).effect, "breathe")
        self.assertEqual(rgb.look_for("focus", "paused", 900, theme).level, 0.25)
        self.assertEqual(rgb.look_for("short", "finished", 300, theme).effect, "flash")

    def test_the_effects(self):
        look = rgb.Look((255, 0, 0), "flash")
        self.assertEqual(rgb.level_at(look, 0.1), 1.0)
        self.assertLess(rgb.level_at(look, 0.4), 0.1)
        self.assertEqual(rgb.level_at(look, 5), 0.35)  # then it waits, dimmed
        breathe = rgb.Look((0, 255, 0), "breathe")
        self.assertAlmostEqual(rgb.level_at(breathe, 0), 0.3)
        self.assertAlmostEqual(rgb.level_at(breathe, 3), 1.0)
        self.assertEqual(rgb.level_at(rgb.Look((1, 2, 3), level=0.25), 7), 0.25)


if __name__ == "__main__":
    unittest.main()
