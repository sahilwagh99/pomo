"""Focus sounds, the audio helpers, Talk to Pomo, and the taskbar button's preview."""
import base64
import io
import json
import sys
import tempfile
import unittest
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import httpx2

from pomodoro import audio, soundscapes, voice
from pomodoro.config import Settings
from pomodoro.engine import TimerEngine
from pomodoro.theme import theme_for


class SoundscapeTests(unittest.TestCase):
    def test_a_loop_that_joins_smoothly_and_is_cached(self):
        with tempfile.TemporaryDirectory() as folder:
            sound = soundscapes.load(Path(folder), "brown")
            samples = sound.samples
            self.assertEqual((len(samples), sound.rate, sound.channels), (soundscapes.N, soundscapes.RATE, 1))
            self.assertTrue(soundscapes.cache_path(Path(folder), "brown").exists())
            steps = sorted(abs(samples[i + 1] - samples[i]) for i in range(0, len(samples) - 1, 7))
            join = abs(samples[0] - samples[-1])
            self.assertLess(join, steps[int(len(steps) * 0.995)] * 1.5)  # no click where the loop restarts
            self.assertLess(max(abs(v) for v in samples), 32767 * 0.9)  # headroom
            self.assertEqual(soundscapes.load(Path(folder), "brown"), sound)  # read back from the cache

    def test_the_recordings(self):
        import sys

        if sys.platform != "win32":
            self.skipTest("decoding MP3 uses Windows' Media Foundation")
        with tempfile.TemporaryDirectory() as folder:
            for name in soundscapes.RECORDINGS:
                with self.subTest(sound=name):
                    sound = soundscapes.load(Path(folder), name)
                    a, ch = sound.samples, sound.channels
                    self.assertEqual((sound.rate, ch), (44100, 2))  # the recording's own quality, in stereo
                    self.assertGreater(len(a) / ch / sound.rate, 15)
                    for c in range(ch):  # the end runs into the start without a click
                        steps = sorted(abs(a[i + ch] - a[i]) for i in range(c, len(a) - ch, 13 * ch))
                        self.assertLess(abs(a[c] - a[len(a) - ch + c]), steps[int(len(steps) * 0.999)])
                    rms = (sum(v * v for v in a[::9]) / len(a[::9])) ** 0.5 / 32767
                    self.assertAlmostEqual(rms, soundscapes.TARGET_RMS[name], delta=0.01)  # as loud as the others
                    cached = soundscapes.cache_path(Path(folder), name, soundscapes.SOUND_DIR / soundscapes.RECORDINGS[name])
                    self.assertTrue(cached.exists())
                    self.assertEqual(soundscapes.load(Path(folder), name), sound)

    def test_without_the_recording_it_makes_one(self):
        with tempfile.TemporaryDirectory() as folder:
            sound = soundscapes.load(Path(folder), "rain", folder=Path(folder) / "nothing-here")
            self.assertEqual((sound.rate, sound.channels, len(sound.samples)), (soundscapes.RATE, 1, soundscapes.N))

    def test_fades_are_trimmed_and_loops_crossfaded(self):
        rate = 1000
        steady = array("h", [1000, -1000] * (rate * 5))  # 10 s of stereo "sound"
        faded = array("h", [0, 0] * (rate // 2)) + steady + array("h", [10, -10] * (rate // 2))
        trimmed = soundscapes.trim_fades(faded, rate, 2)
        self.assertEqual(len(trimmed), len(steady))
        ramp = array("h", [i % 2000 for i in range(rate * 8)])  # mono, 8 s
        loop = soundscapes.make_loop(ramp, rate, 1, fade_s=1.0)
        self.assertEqual(len(loop), rate * 7)  # a second shorter: it was blended into the start
        self.assertEqual(loop[0], ramp[rate * 7])  # the loop starts where its end left off
        self.assertEqual(loop[-1], ramp[rate * 7 - 1])

    def test_levelling_rounds_off_peaks(self):
        quiet = array("h", [300, -300] * 1000 + [9000])
        out = soundscapes.level(quiet, 0.15)
        self.assertLessEqual(max(abs(v) for v in out), 32767)
        self.assertGreater(abs(out[0]), 300)

    def test_events_wrap_around_the_loop(self):
        mix = [0.0] * 10
        soundscapes._place(mix, 8, [1.0, 2.0, 3.0, 4.0], 1.0)
        self.assertEqual(mix, [3.0, 4.0, 0, 0, 0, 0, 0, 0, 1.0, 2.0])


class AudioHelperTests(unittest.TestCase):
    def test_taking_samples_round_the_loop(self):
        piece, pos = audio.take(array("h", [1, 2, 3, 4, 5]), 3, 7)
        self.assertEqual((list(piece), pos), ([4, 5, 1, 2, 3, 4, 5], 0))

    def test_gain_ramps(self):
        out = array("h")
        out.frombytes(audio.scaled(array("h", [1000] * 4), 0.0, 1.0))
        self.assertEqual(list(out), [0, 250, 500, 750])

    def test_wav_round_trip_and_loudness(self):
        pcm = array("h", [0, 8000, -8000, 4000] * 400).tobytes()
        samples, rate = audio.read_wav(audio.wav_bytes(pcm, 16000))
        self.assertEqual((rate, samples.tobytes()), (16000, pcm))
        self.assertGreater(audio.loudness(pcm), 0.5)
        self.assertEqual(audio.loudness(bytes(400)), 0.0)


class VoiceTests(unittest.TestCase):
    def test_replies_read_as_sentences(self):
        text = voice.speakable("# Plan\n1. **Outline** chapter 3\n2. Read [the paper](http://x.y)\n\n`code` done")
        self.assertEqual(text, "Plan. Outline chapter 3. Read the paper. code done")

    def test_who_listens(self):
        s = Settings()
        has = {"openai": True, "gemini": False}
        key = lambda k: has.get(k, False)
        self.assertEqual(voice.engine_for(s, key), "windows")  # Claude can't listen: this PC does
        s.ai_provider = "openai"
        self.assertEqual(voice.engine_for(s, key), "openai")
        s.ai_provider = "gemini"
        self.assertEqual(voice.engine_for(s, key), "windows")  # no Gemini key
        s.voice_input = "gemini"
        self.assertEqual(voice.engine_for(s, key), "gemini")  # your pick wins

    def test_openai_transcription_falls_back_to_whisper(self):
        seen = []

        def handler(request):
            body = request.read()
            seen.append(b"gpt-4o-mini-transcribe" in body and "new" or "whisper")
            if b"gpt-4o-mini-transcribe" in body:
                return httpx2.Response(404, json={"error": {"message": "no such model"}})
            return httpx2.Response(200, json={"text": " Plan my afternoon. "})

        text = voice.transcribe_openai(b"RIFF....", "sk-test", transport=httpx2.MockTransport(handler))
        self.assertEqual((text, seen), ("Plan my afternoon.", ["new", "whisper"]))
        bad = httpx2.MockTransport(lambda request: httpx2.Response(401, json={}))
        with self.assertRaises(RuntimeError):
            voice.transcribe_openai(b"x", "sk-bad", transport=bad)

    def test_gemini_transcription(self):
        def handler(request):
            body = json.loads(request.content)
            audio_part = body["messages"][0]["content"][1]
            self.assertEqual(audio_part["input_audio"]["format"], "wav")
            self.assertEqual(base64.b64decode(audio_part["input_audio"]["data"]), b"WAVDATA")
            return httpx2.Response(200, json={"choices": [{"message": {"content": "Start a focus session"}}]})

        self.assertEqual(voice.transcribe_gemini(b"WAVDATA", "AIza", "gemini-3.5-flash",
                                                 transport=httpx2.MockTransport(handler)), "Start a focus session")


class CuteVoiceTests(unittest.TestCase):
    """Pomo's own voice: read in pieces, sing-song, lifted and softened. Nothing is played here."""

    def test_pieces_start_short_and_keep_every_word(self):
        text = ("Hi! I'm Pomo. " * 6) + ("This sentence just goes on and on without a single stop " * 8)
        groups = voice.pieces(text)
        self.assertLessEqual(sum(len(s) + 1 for s in groups[0]), voice.FIRST_PIECE + 20)
        self.assertTrue(all(len(s) <= voice.PIECE for g in groups for s in g))  # long ones are wrapped
        self.assertEqual(" ".join(" ".join(g) for g in groups).split(), text.split())
        self.assertEqual(voice.pieces(""), [])

    def test_markup_is_escaped_and_a_little_sing_song(self):
        markup = voice.cute_markup(["Salt & pepper <3.", "Ready?", "Okay."])
        self.assertIn("Salt &amp; pepper &lt;3.", markup)
        pitches = [int(part.split("%")[0]) for part in markup.split("pitch='+")[1:]]
        self.assertEqual(pitches[1], max(voice.CUTE_PITCH))  # a question lifts
        self.assertNotEqual(pitches[0], pitches[2])
        self.assertEqual(markup.count("<break"), 3)

    def test_the_lift(self):
        samples = array("h", [int(12000 * __import__("math").sin(i / 7)) for i in range(22050)])
        lifted = voice.lift(samples)
        self.assertAlmostEqual(len(lifted) / len(samples), 1 / voice.CUTE_LIFT, places=2)  # shorter: higher
        self.assertLessEqual(max(map(abs, lifted)), max(map(abs, samples)))  # never louder: no clipping
        self.assertEqual(voice.lift(samples, 1.0, 1.0), samples)  # no lift, no softening: the same sound
        self.assertEqual(len(voice.lift(array("h", [5]))), 1)

    def test_a_stopped_player_stays_quiet(self):
        player = audio.ClipPlayer()
        player.stop()
        self.assertTrue(player.stopped)
        player.play(array("h", [1000] * 100), 22050)  # returns at once, without opening a device
        player.reset()
        self.assertFalse(player.stopped)


@unittest.skipUnless(sys.platform == "win32", "Windows voices")
class SpeakerTests(unittest.TestCase):
    """The speaker with a stand-in for PowerShell (it writes the pieces' sound files) and for the player."""

    def setUp(self):
        from PySide6.QtCore import QCoreApplication

        self.app = QCoreApplication.instance()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name)
        self.played, self.scripts, self.procs = [], [], []
        cache, scripts, procs = self.cache, self.scripts, self.procs

        class FakeProc:
            def __init__(self, args, **_kwargs):
                scripts.append(base64.b64decode(args[-1]).decode("utf-16-le"))
                lines = []
                bases = sorted(cache.glob("speak_*_*.txt"), key=lambda f: int(f.stem.rsplit("_", 1)[1]))
                for i, txt in enumerate(bases):
                    pcm = array("h", [int(8000 * ((k % 110) / 55 - 1)) for k in range(4410)]).tobytes()
                    txt.with_suffix(".wav").write_bytes(audio.wav_bytes(pcm, 22050))
                    lines.append(f"READY:{i}\n".encode())
                self.stdout = io.BytesIO(b"".join(lines))
                self.killed = False
                procs.append(self)

            def poll(self):
                return 0

            def wait(self):
                return 0

            def kill(self):
                self.killed = True

        patches = [mock.patch.object(voice.subprocess, "Popen", FakeProc),
                   mock.patch.object(audio.ClipPlayer, "play", lambda player, s, rate, volume=1.0:
                                     self.played.append((len(s), rate, volume)))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def run_until(self, done):
        from PySide6.QtTest import QTest

        for _ in range(150):
            if done():
                return
            QTest.qWait(20)

    def make_speaker(self):
        """A speaker that lasts until its reading threads are done with it: otherwise the last of them to
        finish can hold the last reference, and a Qt object deleted on that thread is a crash later on."""
        import threading

        speaker = voice.Speaker(self.cache)

        def tidy():
            for thread in threading.enumerate():
                if thread.name.startswith("pomo-voice"):
                    thread.join(5)
            speaker.deleteLater()

        self.addCleanup(tidy)
        return speaker

    def test_reads_a_reply_in_pieces_then_tidies_up(self):
        speaker = self.make_speaker()
        events = []
        speaker.started.connect(lambda: events.append("started"))
        speaker.finished.connect(lambda: events.append("finished"))
        text = "Hi! I'm Pomo. " + "Let's take a short break and stretch a little, shall we? " * 6
        speaker.speak(text, "", 60, cute=True)
        self.assertTrue(speaker.speaking)
        self.run_until(lambda: "finished" in events)
        self.assertEqual(events, ["started", "finished"])
        self.assertFalse(speaker.speaking)
        self.assertEqual(len(self.played), len(voice.pieces(voice.speakable(text))))
        self.assertTrue(all(n < 4410 and rate == 22050 and volume == 0.6 for n, rate, volume in self.played))
        self.assertIn("SpeakSsml", self.scripts[0])
        self.assertEqual(list(self.cache.iterdir()), [])  # Pomo's words don't stay on disk

    def test_the_plain_voice_is_left_as_it_is(self):
        speaker = self.make_speaker()
        done = []
        speaker.finished.connect(lambda: done.append(1))
        speaker.speak("Hello there.", "Microsoft Zira Desktop", 80, cute=False)
        self.run_until(lambda: done)
        self.assertEqual(self.played, [(4410, 22050, 0.8)])
        self.assertIn("$s.Speak($text)", self.scripts[0])
        self.assertIn("SelectVoice('Microsoft Zira Desktop')", self.scripts[0])

    def test_stopping_says_finished_once(self):
        speaker = self.make_speaker()
        events = []
        speaker.finished.connect(lambda: events.append("finished"))
        speaker.speak("One. Two. Three.", cute=True)
        speaker.stop()
        speaker.stop()
        self.run_until(lambda: False if not events else True)
        from PySide6.QtTest import QTest

        QTest.qWait(200)  # anything the reading threads were going to say has arrived
        self.assertEqual(events, ["finished"])
        self.assertFalse(speaker.speaking)


class TaskbarTests(unittest.TestCase):
    def test_the_hover_preview(self):
        from pomodoro.taskbar import TaskbarButton

        settings = Settings()
        engine = TimerEngine(settings)
        engine.start()
        ctrl = SimpleNamespace(engine=engine, settings=settings, theme=theme_for("light"),
                               icon=__import__("PySide6.QtGui", fromlist=["QIcon"]).QIcon(),
                               current_outfit=lambda: "headband", agent_signal=lambda: None,
                               mode_label=lambda: engine.mode.label)
        button = TaskbarButton(ctrl)
        image = button.thumbnail(200, 110)
        self.assertEqual((image.width(), image.height()), (200, 110))
        colors = {image.pixel(x, y) for x in range(0, 200, 4) for y in range(0, 110, 4)}
        self.assertGreater(len(colors), 8)  # the ring, Pomo and the time, not just the page
        engine.pause()
        button.refresh(force=True)  # not shown: nothing to do, and nothing breaks


if __name__ == "__main__":
    unittest.main()
