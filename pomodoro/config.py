"""User settings, persisted as JSON in the per-user data folder."""
from __future__ import annotations

import copy
import json
import os
import shutil
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import APP_NAME, LEGACY_NAME, skills, studypath
from .habits import MAX_HABITS, clean as clean_habits
from .providers import PROVIDERS, default_model

AI_MODELS = dict(PROVIDERS["anthropic"].models)  # Claude model id -> label

SOUND_NAMES = ("Chime", "Bell", "Digital", "Soft")
OUTFITS = {  # Pomo's wardrobe: key -> label
    "blossom": "Sakura blossom",
    "headphones": "Headphones",
    "beanie": "Cozy beanie",
    "party": "Party hat",
    "crown": "Crown",
    "bow": "Ribbon bow",
    "glasses": "Round glasses",
    "none": "Nothing",
    "hardhat": "Hard hat",
    "nightcap": "Nightcap",
    "headband": "Sweatband",
    "sunhat": "Sun hat",
    "chefhat": "Chef's hat",
    "beret": "Beret",
    # earned in the focus garden
    "catears": "Cat ears",
    "flowercrown": "Flower crown",
    "gradcap": "Graduation cap",
    "wizard": "Wizard hat",
    # earned with daily quests
    "starclip": "Star clip",
    "bunnyears": "Bunny ears",
    "strawberry": "Strawberry hat",
}
UNLOCKS = {"catears": 10, "flowercrown": 25, "gradcap": 50, "wizard": 100}  # outfit -> lifetime pomodoros
QUEST_UNLOCKS = {"starclip": 5, "bunnyears": 15, "strawberry": 30}  # outfit -> daily quests finished
FOCUS_SOUNDS = {"off": "Off", "rain": "Rain", "cafe": "Café murmur", "brown": "Brown noise", "lofi": "Lo-fi loop"}
AUTO_TASK = ("ask", "auto", "off")  # name sessions after the project in your editor
VOICE_INPUT = ("auto", "windows", "openai", "gemini")  # who turns your voice into text
ORB_SIZES = {"Small": 150, "Medium": 190, "Large": 230}
THEME_KEYS = ("light", "sakura", "lavender", "peach", "mint", "lemon", "sky", "coral", "hojicha", "earlgrey", "cotton",
              "dark", "blueberry", "plum", "forest", "rosewood", "midnight", "ink", "deepsea", "pumpkin")  # see theme.THEMES
DEFAULT_DISTRACTING = ("youtube", "netflix", "twitch", "tiktok", "instagram", "facebook", "reddit", "twitter",
                       "9gag", "prime video", "disney+", "steam")
HOTKEYS = {  # action -> (setting, label)
    "toggle": ("hotkey_toggle", "Start or pause the timer"),
    "skip": ("hotkey_skip", "Skip to the next session"),
    "park": ("hotkey_park", "Park a thought"),
    "music": ("hotkey_music", "Play or pause music"),
    "show": ("hotkey_show", "Show or hide the timer"),
    "talk": ("hotkey_talk", "Talk to Pomo (hold while you speak)"),
}


def _appdata_root() -> Path:
    base = os.environ.get("APPDATA")
    return Path(base) if base else Path.home() / ".config"


def default_data_dir() -> Path:
    return _appdata_root() / APP_NAME


def migrate_legacy_data() -> bool:
    """Copy the data folder of FocusOrb (this app before 1.2) to Pomo's, once.

    The old folder is left in place as a backup. Returns True if anything was copied.
    """
    new, old = default_data_dir(), _appdata_root() / LEGACY_NAME
    if new.exists() or not old.is_dir():
        return False
    shutil.copytree(old, new, ignore=shutil.ignore_patterns("cache"))
    # Pomo is a fresh start: open as the island and say hello once, like a new install
    settings_file = new / "settings.json"
    try:
        data = json.loads(settings_file.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.update(display_mode="island", island_autohide=False, welcomed=False)
            settings_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass
    return True


@dataclass
class Settings:
    # Timer
    focus_min: int = 25
    short_min: int = 5
    long_min: int = 15
    sessions_before_long: int = 4
    daily_goal: int = 8
    auto_start_breaks: bool = True  # kept for old settings files: the timer now always flows on, until you pause it
    auto_start_focus: bool = True
    flow_set: bool = False          # 1.12 turned auto-start on for focus too, once, for copies from before

    # Alerts
    desktop_notifications: bool = True
    popup_card: bool = True
    sound_enabled: bool = True
    sound_name: str = "Chime"
    volume: int = 70
    sound_repeat: int = 2
    idle_reminder_min: int = 0  # 0 = off

    # Appearance
    theme: str = "light"  # light (Matcha), sakura, lavender, peach, mint, dark (Cocoa), blueberry, plum
    display_mode: str = "island"  # "island" (pill at the top of the screen, the first impression) | "orb"
    show_buddy: bool = True    # Pomo, the focus buddy
    pomo_outfit: str = "blossom"
    outfit_follows: bool = True  # Pomo dresses for what you're doing (sweatband in focus, sun hat on breaks...)
    treats: int = 0          # earned one per finished focus session, fed by clicking the dango
    treats_fed: int = 0
    game_best: int = 0       # Petal Catch high score
    island_autohide: bool = False  # tuck into a sliver when idle (off: the pill stays visible)
    island_edge: str = "top"       # the screen edge the island sits on: top, bottom, left or right
    island_along: float = 0.5      # how far along that edge (0 = left or top end, 1 = the other end)
    island_screen: str = ""        # the screen it's on, by name ("" or one that's gone: the main screen)
    welcomed: bool = False          # the first-run welcome card has been shown
    orb_size: int = 190
    opacity: int = 100
    fade_when_away: bool = True
    always_on_top: bool = True
    show_task: bool = True
    focus_color: str = ""  # "" = theme default
    short_color: str = ""
    long_color: str = ""

    # Coding agents (Claude Code)
    agent_approvals: bool = True      # answer permission requests from Pomo
    approval_wait_s: int = 60         # then Claude Code asks in the terminal instead
    agent_notify_finish: bool = True
    agent_notify_after_s: int = 30    # only for turns at least this long
    agent_break_hint: bool = True     # suggest a break while an agent works on a long task
    agent_break_after_s: int = 120
    agent_questions: bool = True      # answer Claude's multiple-choice questions in Pomo
    agent_reply: bool = True          # reply to Claude in Pomo when a turn ends (while you're away from the terminal)
    agent_reply_wait_s: int = 45      # how long Claude waits for that reply
    agent_reviews: bool = True        # when an agent changes files, suggest reviewing them as a focus task
    agent_mochis: bool = True         # a little mochi for every agent, beside Pomo on the timer
    reviews: list[dict] = field(default_factory=list)  # {"project", "agent", "files", "added", "removed", "at"}

    # Focus helpers
    rate_sessions: bool = True         # ask "how was that?" after each focus session
    suggest_length: bool = True        # suggest a better focus length from those answers
    length_tip_date: str = ""          # last suggestion (at most one a week)
    away_after_min: int = 5            # notice when nobody has touched the PC this long (0 = off); never pauses
    focus_guard: bool = False          # notice distracting apps and sites during focus (opt-in)
    distracting: list[str] = field(default_factory=lambda: list(DEFAULT_DISTRACTING))
    quiet_focus: bool = True           # hold Pomo's non-urgent alerts until the break
    break_card: bool = True            # when a break starts: breathe, parked thoughts, play
    break_recap: bool = True           # when a break ends: "Where was I?" with your task, window and agent news
    cheer_on: bool = True              # a few warm words from Pomo at halfway, 5 minutes left and the last minute
    auto_task: str = "ask"             # name a session after the project in your editor: ask | auto | off
    hotkeys_on: bool = True
    hotkey_toggle: str = "Ctrl+Alt+Shift+P"
    hotkey_skip: str = "Ctrl+Alt+Shift+K"
    hotkey_park: str = "Ctrl+Alt+Shift+N"
    hotkey_music: str = "Ctrl+Alt+Shift+M"
    hotkey_show: str = "Ctrl+Alt+Shift+H"
    hotkey_talk: str = "Ctrl+Alt+Shift+Space"

    # Music (whatever plays on this PC: Spotify, YouTube in a browser, ...)
    music_controls: bool = True   # show what's playing, with play/pause and skip
    pomo_listens: bool = True     # Pomo wears headphones and sways along while music plays
    music_follows: bool = False   # play while focusing, pause on breaks (opt-in: it touches your music)

    # Focus sounds, made on this PC (no downloads)
    focus_sound: str = "off"          # off | rain | cafe | brown | lofi
    focus_sound_volume: int = 45
    focus_sound_only_focus: bool = False  # on: only while a focus session runs; off: loops until you turn it off

    # Talk to Pomo
    voice_input: str = "auto"     # auto (the chat's provider if it can listen, else this PC) | windows | openai | gemini
    voice_replies: bool = False   # Pomo reads its replies aloud
    voice_name: str = ""          # a Windows voice; "" lets Pomo pick a soft one
    voice_cute: bool = True       # Pomo's own voice: higher, sing-song and soft (made on this PC)

    # AI (Ask Pomo): your own key, with the provider and model you pick
    ai_provider: str = "anthropic"    # anthropic | openai | gemini | xai | openrouter
    ai_model: str = "claude-opus-5-5"  # the Claude model
    ai_models: dict = field(default_factory=dict)  # other providers: provider -> model id
    review_hour: int = 18             # offer an end-of-day review from this hour (0 = off)
    review_date: str = ""             # last day it was offered

    # Plan: tasks Ask Pomo (or you) lined up, worked through one focus session at a time
    task_queue: list[dict] = field(default_factory=list)  # {"task": str, "pomodoros": int}

    # Focus garden
    unlocks_seen: list[str] = field(default_factory=list)  # outfits whose unlock was celebrated

    # Daily quests and badges
    quests_on: bool = True
    quest_day: str = ""                                     # the day today's quests were picked
    quests: list[str] = field(default_factory=list)         # today's quests
    quests_done: list[str] = field(default_factory=list)    # today's finished quests
    quest_counts: dict = field(default_factory=dict)        # today's counters (breaths, parked thoughts...)
    badges: dict = field(default_factory=dict)              # badge -> times earned
    quests_total: int = 0                                   # quests ever finished (they unlock outfits)

    # Study coach: your path, starting small, and a study log in English (see studypath.py, studylog.py)
    study_path: dict = field(default_factory=dict)  # the goal, its weeks, milestones and steps
    morning_card: bool = True       # the first card of the day: today's step, and starting small
    morning_date: str = ""          # the day it was last shown
    starter_min: int = 10           # "Just 10 minutes": a starter session's length
    log_prompt: bool = True         # in the evening, ask for a few sentences in English about the day
    log_prompt_date: str = ""
    app_lock: bool = False          # during focus, put the apps you locked away (see applock.py)
    locked_apps: list[str] = field(default_factory=list)  # exe names, lowercase, without .exe
    lock_strict: bool = False       # close them instead of minimizing
    ultra_on: bool = False          # Ultra focus: Pomo powers up, and ultra_apps stay locked until you power down
    ultra_apps: list[str] = field(default_factory=list)
    ultra_start_focus: bool = True  # going Ultra starts a focus session
    app_names: dict = field(default_factory=dict)  # exe -> the name on the shortcut you dragged in

    # The learning loop and focus training (see learnloop.py)
    learn_loop: bool = True         # a curious question before a step, teach Pomo after it, review cards
    curious: dict = field(default_factory=dict)  # the open curious question: task, question, guess, day
    ladder_on: bool = False         # the focus ladder: sessions grow as you finish them
    ladder_min: int = 10            # its current focus length
    ladder_goal: int = 45           # where it stops growing
    ladder_streak: int = 0          # clean sessions in a row at ladder_min
    ladder_misses: int = 0          # sessions stopped early in a row
    study_with_pomo: bool = True    # Pomo reads his own book beside you while you focus

    # Your path as a game, and the focus wallpaper (see skills.py, wallpaper.py)
    xp: int = -1                    # -1 until it's first counted from your history
    xp_day: str = ""
    xp_today: int = 0
    tree_seen: list[str] = field(default_factory=list)  # steps whose unlock the skill tree already celebrated
    path_map: dict = field(default_factory=dict)        # the big picture: summary, what each step is for, links
    focus_wallpaper: bool = False   # while you focus, a calm scene on your desktop wallpaper
    wallpaper_scene: str = "auto"   # a scene key from wallpaper.SCENES, or "auto": they take turns
    wallpaper_every_min: int = 10   # on "auto", a new scene every this many minutes of focus (0 = per session)
    wallpaper_next: int = 0         # on "auto", where the next session starts in the list

    # Habits, and the rank you earn by keeping them (see habits.py)
    habits: list[dict] = field(default_factory=list)  # {"id", "name", "goal" (days a month), "since", "until"}
    habit_target: int = 0           # habits a day for a win; 0 = what the monthly goals add up to
    habit_day: str = ""             # the last day whose result was shown
    show_rank: bool = True          # the rank medal and its progress on the timer
    habit_remind_hour: int = 21     # in the evening, a nudge to tick today's habits (0 = off)
    habit_remind_date: str = ""

    # Pomo's room (see room.py)
    room: dict = field(default_factory=dict)                # spot -> the item you put there ("" = left empty)
    room_seen: list[str] = field(default_factory=list)      # items whose arrival was announced

    # Notes (see notes.py): plain Markdown files in a folder, which Obsidian can open too
    notes_dir: str = ""      # "" until notes are first opened, then Documents\Pomo Notes unless you pick another
    notes_daily: bool = True  # Pomo keeps today's sessions and parked thoughts in a daily note
    sticky_startup_offered: bool = False  # asked once, with the first sticky note, to start with Windows
    diagram_draft: str = ""   # the Mermaid diagram you were drawing (see diagram_window.py), kept until you save it
    diagram_note: str = ""    # the note in "Diagrams" that diagram was saved to, so saving again writes over it
    mindmap_draft: str = ""   # the mind map you were building (see mindmap_window.py), as an outline
    mindmap_note: str = ""    # the note in "Mind maps" that map was saved to, so saving again writes over it

    # The panel (see panel.py): the big expanded view, with tabs and cards
    panel_on: bool = True        # off: the island opens up the classic way, and clicking the orb does nothing
    panel_tab: str = "home"      # the tab it opens on
    clipboard_on: bool = True    # remember what you copy (in memory only, never on disk) for the Clipboard tab
    shelf_items: list[str] = field(default_factory=list)    # files you dropped on the Shelf (their paths)
    launcher_apps: list[str] = field(default_factory=list)  # apps pinned to the Launcher (.exe, .lnk or .url paths)
    weather_place: dict = field(default_factory=dict)       # {"name", "lat", "lon"}: {} = no weather

    # Gaming mode (see gaming.py): when a game is in front, the timer turns into a telemetry readout
    gaming_on: bool = True       # notice games and switch to gaming mode by itself
    gaming_games: list[str] = field(default_factory=list)   # exe names you said are games
    gaming_not_games: list[str] = field(default_factory=list)  # exe names you said aren't
    gaming_fps_asked: bool = False  # the one-time FPS permission was offered

    # Mini games
    stack_best: int = 0      # Mochi Stack: the tallest tower
    memory_best: int = 0     # Memory Match: fewest moves (0 = not played yet)
    typing_best: int = 0     # Typing Race: best words per minute on sentences
    typing_best_words: int = 0  # and on single words
    typing_mode: str = "sentences"  # the last mode you raced: sentences or words
    typing_runs: list[dict] = field(default_factory=list)  # {"at", "mode", "wpm", "acc"}, the last 200

    # General
    start_with_windows: bool = False
    taskbar_button: bool = True  # the countdown on Pomo's taskbar button, with play, pause and skip on hover
    auto_update: bool = True     # check GitHub for new versions, get them ready, and offer a one-click update
    quiet_updates: bool = True   # bug fixes (1.16.4 after 1.16.3) install themselves while you're away

    # Updates (see updater.py)
    last_version: str = ""       # the version that last ran: a change means Pomo was just updated
    update_version: str = ""     # the newest version GitHub has, when it's newer than this one
    update_file: str = ""        # its installer, downloaded and verified
    update_page: str = ""        # its release page: what's new
    update_notes: str = ""       # a few lines of its release notes
    update_tries: int = 0        # installs of it started (a few that don't take, and Pomo stops trying)
    update_notified: str = ""    # the version a "new version available" card was shown for
    update_offered: str = ""     # the day the "ready to update" card was last shown ("Later" means tomorrow)
    update_checked: str = ""     # when GitHub was last asked
    update_ready_at: str = ""    # when it was downloaded and verified (a bug fix waits this long to go quietly)
    quiet_updated: bool = False  # the last update went in while you were away: say so when you're back
    dashboard_range: int = 7  # 0 = all time

    # Runtime state that survives restarts
    orb_cx: int | None = None  # center of the orb's circle, in screen coordinates
    orb_cy: int | None = None
    orb_x: int | None = None   # 1.0 stored the window corner; read once for migration
    orb_y: int | None = None
    current_task: str = ""
    recent_tasks: list[str] = field(default_factory=list)
    cycle_index: int = 0
    cycle_date: str = ""

    @classmethod
    def load(cls, path: Path) -> "Settings":
        settings = cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return settings
        if not isinstance(raw, dict):
            return settings
        for f in fields(cls):
            if f.name in raw and _compatible(getattr(settings, f.name), raw[f.name]):
                setattr(settings, f.name, raw[f.name])
        if not settings.flow_set:  # from before 1.12: breaks and focus now follow each other by themselves
            settings.auto_start_breaks = settings.auto_start_focus = True
            settings.flow_set = True
        settings.clamp()
        return settings

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def copy(self) -> "Settings":
        return copy.deepcopy(self)

    def update_from(self, other: "Settings") -> None:
        for f in fields(self):
            setattr(self, f.name, copy.deepcopy(getattr(other, f.name)))

    def clamp(self) -> None:
        self.focus_min = _clip(self.focus_min, 1, 180)
        self.short_min = _clip(self.short_min, 1, 60)
        self.long_min = _clip(self.long_min, 1, 120)
        self.sessions_before_long = _clip(self.sessions_before_long, 1, 12)
        self.daily_goal = _clip(self.daily_goal, 1, 48)
        self.volume = _clip(self.volume, 0, 100)
        self.sound_repeat = _clip(self.sound_repeat, 1, 5)
        self.idle_reminder_min = _clip(self.idle_reminder_min, 0, 240)
        self.opacity = _clip(self.opacity, 30, 100)
        self.orb_size = _clip(self.orb_size, 130, 260)
        if self.sound_name not in SOUND_NAMES:
            self.sound_name = SOUND_NAMES[0]
        if self.theme not in THEME_KEYS:
            self.theme = "light"
        self.treats = _clip(self.treats, 0, 9)
        if self.pomo_outfit not in OUTFITS:
            self.pomo_outfit = "blossom"
        if self.display_mode not in ("orb", "island"):
            self.display_mode = "island"
        if self.island_edge not in ("top", "bottom", "left", "right"):
            self.island_edge = "top"
        self.island_along = max(0.0, min(1.0, float(self.island_along)))
        self.approval_wait_s = _clip(self.approval_wait_s, 15, 300)
        self.agent_notify_after_s = _clip(self.agent_notify_after_s, 0, 3600)
        self.agent_break_after_s = _clip(self.agent_break_after_s, 30, 1800)
        self.agent_reply_wait_s = _clip(self.agent_reply_wait_s, 10, 300)
        self.away_after_min = _clip(self.away_after_min, 0, 60)
        self.review_hour = _clip(self.review_hour, 0, 23)
        self.distracting = [w.strip().lower() for w in self.distracting if isinstance(w, str) and w.strip()][:40]
        self.task_queue = [{"task": str(t["task"]).strip()[:120], "pomodoros": _clip(t.get("pomodoros", 1), 1, 12)}
                           for t in self.task_queue
                           if isinstance(t, dict) and isinstance(t.get("task"), str) and t["task"].strip()
                           and isinstance(t.get("pomodoros", 1), int)][:20]
        self.unlocks_seen = [k for k in self.unlocks_seen if k in UNLOCKS or k in QUEST_UNLOCKS]
        if self.focus_sound not in FOCUS_SOUNDS:
            self.focus_sound = "off"
        self.focus_sound_volume = _clip(self.focus_sound_volume, 0, 100)
        if self.auto_task not in AUTO_TASK:
            self.auto_task = "ask"
        if self.voice_input not in VOICE_INPUT:
            self.voice_input = "auto"
        self.reviews = [r for r in self.reviews if isinstance(r, dict) and isinstance(r.get("project"), str)
                        and isinstance(r.get("files"), list)][-10:]
        self.quests = [q for q in self.quests if isinstance(q, str)][:3]
        self.quests_done = [q for q in self.quests_done if q in self.quests]
        self.quest_counts = {k: v for k, v in self.quest_counts.items()
                             if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool)}
        self.badges = {k: v for k, v in self.badges.items()
                       if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v > 0}
        self.quests_total = max(0, int(self.quests_total))
        self.study_path = studypath.clean(self.study_path)
        self.starter_min = _clip(self.starter_min, 3, 20)
        self.ladder_goal = _clip(self.ladder_goal, 10, 120)
        self.ladder_min = _clip(self.ladder_min, 5, self.ladder_goal)
        self.ladder_streak = max(0, int(self.ladder_streak))
        self.ladder_misses = max(0, int(self.ladder_misses))
        self.curious = {k: v[:300] for k, v in self.curious.items() if isinstance(k, str) and isinstance(v, str)}
        self.xp = max(-1, int(self.xp))
        self.xp_today = max(0, int(self.xp_today))
        self.tree_seen = [k[:120] for k in self.tree_seen if isinstance(k, str)][-300:]
        self.path_map = skills.clean_map(self.path_map)
        self.habits = clean_habits(self.habits)
        self.habit_target = _clip(self.habit_target, 0, MAX_HABITS)
        self.habit_remind_hour = _clip(self.habit_remind_hour, 0, 23)
        self.locked_apps = _exe_names(self.locked_apps)
        self.ultra_apps = _exe_names(self.ultra_apps)
        keep = set(self.locked_apps) | set(self.ultra_apps)
        self.app_names = {k: v.strip()[:60] for k, v in self.app_names.items()
                          if isinstance(k, str) and isinstance(v, str) and v.strip() and k in keep}
        self.room = {k: v for k, v in self.room.items() if isinstance(k, str) and isinstance(v, str)}
        self.room_seen = [k for k in self.room_seen if isinstance(k, str)]
        self.stack_best = max(0, int(self.stack_best))
        self.memory_best = max(0, int(self.memory_best))
        self.typing_best = max(0, int(self.typing_best))
        self.typing_best_words = max(0, int(self.typing_best_words))
        if self.typing_mode not in ("sentences", "words"):
            self.typing_mode = "sentences"
        self.typing_runs = [r for r in self.typing_runs if isinstance(r, dict) and r.get("mode") in ("sentences", "words")
                            and isinstance(r.get("wpm"), int) and isinstance(r.get("acc"), int)][-200:]
        if self.ai_provider not in PROVIDERS:
            self.ai_provider = "anthropic"
        if not self.ai_model.strip():  # any model id may be typed in; just not an empty one
            self.ai_model = default_model("anthropic")
        self.ai_models = {k: v.strip() for k, v in self.ai_models.items()
                          if k in PROVIDERS and k != "anthropic" and isinstance(v, str) and v.strip()}
        if self.dashboard_range not in (0, 7, 30, 90):
            self.dashboard_range = 7
        self.recent_tasks = [t for t in self.recent_tasks if isinstance(t, str) and t.strip()][:12]

    def remember_task(self, task: str) -> None:
        task = task.strip()
        self.current_task = task
        if task:
            self.recent_tasks = [task] + [t for t in self.recent_tasks if t != task][:11]


def _exe_names(names: list) -> list[str]:
    """App names to lock: lowercase, without a folder or .exe, never Pomo or Explorer, at most 30."""
    apps: list[str] = []
    for name in names:
        if isinstance(name, str):
            name = name.strip().lower().rsplit("\\", 1)[-1].removesuffix(".exe")
            if name and name not in apps and name not in ("pomo", "explorer"):
                apps.append(name)
    return apps[:30]


def _clip(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(value)))


def _compatible(default, value) -> bool:
    if default is None:
        return value is None or (isinstance(value, int) and not isinstance(value, bool))
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, int | float) and not isinstance(value, bool)
    if isinstance(default, str):
        return isinstance(value, str)
    if isinstance(default, list):
        return isinstance(value, list)
    if isinstance(default, dict):
        return isinstance(value, dict)
    return False
