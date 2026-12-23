<div align="center">

<img src="docs/icon.png" alt="Pomo, a little matcha mochi with a sakura blossom" width="96">

# Pomo

**A cozy Pomodoro timer for Windows, starring Pomo the matcha mochi. It comes with a focus dashboard, little games, and an eye on your coding agents.**

<a href="../../releases/latest/download/Pomo-Setup.exe"><img src="https://img.shields.io/badge/Download%20for%20Windows-6f9d60?style=for-the-badge" alt="Download Pomo for Windows" height="40"></a>

<sub>Windows 10 or 11 (64-bit) &middot; free &middot; no admin rights needed &middot; <a href="../../releases/latest/download/Pomo-portable.zip">portable zip</a> &middot; <a href="../../releases">all releases</a></sub>

<br><br>

<img src="docs/hero.png" alt="Pomo's island at the top of the screen, with the first-launch card: Keep the island or Switch to orb" width="503">

</div>

## Install

1. Click **Download for Windows** above. You get `Pomo-Setup.exe`, and there is no need to download the source code.
2. Run it. The installer is not code-signed, so Windows SmartScreen may say *"Windows protected your PC"*. Click **More info**, then **Run anyway**.
3. Choose whether you want a desktop shortcut and whether Pomo should run on startup, then click **Finish**.

Pomo opens as a little island at the top of your screen and says hi. Prefer a round timer you can drag anywhere? Click **Switch to orb** on the welcome card, or the style button on the timer whenever you like.

- **Update:** Pomo updates itself. It checks GitHub every hour. When a new version is out, it downloads it in the background, checks it against GitHub's checksum, and pops up *Pomo 1.6.0 is available* with **Update now**: one click and Pomo restarts on the new version, history and settings kept. During a focus session the card waits for your break, and when you're away it waits for you to come back. Unanswered, it comes back a couple of hours later; *Later* waits until tomorrow (or click *Update* on the panel's Pomo tab). With the timer hidden, you get a Windows notification instead: click it to update. On 1.4 or earlier, download and run the newest installer once; from 1.5 on, updates come to you. The portable zip shows a download link instead.
- **Bug fixes go in by themselves:** a bug fix (1.17.1 after 1.17.0) doesn't ask. It installs the next time no timer is running or paused and you've stepped away, and when you're back Pomo says *Pomo updated itself to 1.17.1*. If no such moment comes within two days, it asks like any update. New features always ask. Turn it off in Settings, General.
- **If Pomo can't start:** it fixes itself. A version that fails at launch (as 1.16.1 and 1.16.2 did) gets the fixed version from GitHub, checks it against GitHub's checksum, installs it quietly and opens again. When no fix is out yet, a small Windows message says so and points to `crash.log`. The portable zip is pointed to the download page.
- **Uninstall:** *Settings > Apps > Installed apps > Pomo*. You will be asked whether to keep your history.
- **No installer:** download the [portable zip](../../releases/latest/download/Pomo-portable.zip), extract it anywhere and run `Pomo.exe`.

### Coming from FocusOrb?

Pomo used to be called FocusOrb. Run `Pomo-Setup.exe` and it removes FocusOrb for you. On its first launch, Pomo brings over your history, settings, saved API key and Claude Code connection. The old `%APPDATA%\FocusOrb` folder is left in place as a backup.

## What's inside

- **Pomo, your focus buddy.** A soft matcha mochi who lives on your timer, watches your cursor, breathes, stretches and reacts to everything (see [Meet Pomo](#meet-pomo)).
- **Two timer styles, one click apart.** A slim island on the edge of the screen (the top, until you drag it to another edge), or a round orb you can drag anywhere. The style button on the timer switches between them.
- **Buttons right on the timer.** Ask Pomo, the dashboard, notes, sticky notes, the timer style and settings are on the timer itself.
- **Everything else, one click away.** Right-click the timer and the panel opens on its Pomo tab: talk to Pomo, study, games, breathing, Pomo's room, quests, themes, outfits, the timer style, your daily goal and the app itself, all as buttons. No long menu to dig through.
- **The panel.** Rest on the island (or click the orb) and a wide panel drops down, with tabs for the timer, notes, music, your coding agents, habits, a calendar with the weather, system controls, gaming, clipboard history, a shelf for files, an app launcher and your recent documents.
- **Gaming mode.** With a game in front, the timer turns into a readout of FPS, GPU and CPU use and temperatures. No timers while you play.
- **Editable time.** Double-click the time and type `30`, `45:00` or `1:30:00`, or scroll over it to add or remove minutes.
- **A timer that never stops on its own.** Start it once and it runs the whole loop by itself: focus, break, focus, long break, and round again, for as many loops as you like, until you pause it. Dots show your place in the cycle before the long break, and *3/8 today* tracks your daily goal.
- **Alerts when a session ends:** a Windows notification, a sound (four built in), a pop-up card with *Pause* / *Skip* (the next session has already started, so the timer never waits for you) and a one-tap *How was that?*, and a soft glow on the timer.
- **Pomo helps you focus.** It learns your best session length from one-tap ratings, gives you a side-eye when YouTube sneaks into a focus session, lets you park stray thoughts with a hotkey, and notices when you step away (the timer keeps going).
- **"Where was I?" after breaks.** When a break ends, Pomo shows your task, the window you were working in, what your agents did while you were away and your parked thoughts. One click brings that window back to the front.
- **Sessions named for you.** Pomo picks up the project and git branch open in your editor and offers it as the session's task, so the dashboard shows focus per project with no typing.
- **Focus sounds.** Real rain and café recordings, brown noise and a soft lo-fi loop, playing on a seamless loop with nothing to download. Pomo puts on headphones and listens too.
- **Talk to Pomo.** Hold a shortcut and ask out loud, and hear the replies in Pomo's own cute voice.
- **Pomo on the taskbar.** The countdown fills Pomo's taskbar button, with reset, play/pause and skip when you hover it, like a music player.
- **Agent-paced pomodoros.** Take your break while your agent works on a long task, and get agent news on your break instead of in the middle of focus.
- **Ask Pomo can act.** "45 minutes on the thesis, then 10 off, three rounds" sets up the plan and starts the timer.
- **Breathe with Pomo.** A short guided break: box breathing, rest your eyes, stretch.
- **A study coach.** Not sure what to study next? Ask Pomo builds you a path of small steps toward one goal, and Pomo always knows today's step. Start with *just 10 minutes* when it's hard to begin, and write a few sentences in English each evening, with gentle notes on your English if you like.
- **Learn it for real.** A curious question before each step, Teach Pomo after it, and review cards that come back over days, so studying turns into understanding (and, slowly, interest).
- **Focus training.** A focus ladder that grows your sessions as you succeed, 90 seconds to ride out an urge, and Pomo reading his own book beside you while you study.
- **Your path as a game.** Focus earns XP and levels, and your path becomes a skill tree where each finished step unlocks with a burst. The big picture maps how your steps connect, and a focus wallpaper gives your desktop a calm landscape while you work, a new one every few minutes if you like.
- **Habits, with a rank to earn.** Track your habits month by month, like a habit tracker spreadsheet (or import yours from Excel). Every day is a ranked match: +30 points for reaching your daily target, +15 for half of it, -30 for less. Climb eight medals from Rookie to Eternal, worn on your timer with an arc that fills toward your next star.
- **Notes that link up.** Markdown notes that format as you type, `[[links]]` between them, #tags, search and a graph of how it all connects. They're plain files in a folder (Obsidian opens it too), with a note for each step and task, and a daily note Pomo fills with your focus sessions.
- **Diagrams and mind maps.** Type Mermaid code and see the diagram right beside it, or map out an idea branch by branch. Both save into your notes.
- **Sticky notes.** As many as you like, anywhere on your screen, in your theme's colors, with bullets, tick-boxes and strikethrough. Set one to remind you at 6 PM and it bounces to the front while Pomo hops and tells you.
- **App lock.** Games and other apps you lock are put away while you focus, with a card to get you back to work.
- **Ultra focus.** For the days you need to go all in: Pomo powers up (spiky golden hair, fire in his eyes, a crackling golden aura) and the apps you drag in stay blocked, breaks included, until you power down.
- **Daily quests and badges.** Three small goals a day, like "2 pomodoros before 10 AM", with a badge for each and new outfits now and then.
- **Focus garden.** A sakura tree that grows with every pomodoro and unlocks new outfits.
- **Pomo's room.** A cozy room on the dashboard that fills up with furniture you earn from focus hours, quests and Perfect days. Swap things around with a click.
- **Global shortcuts.** Start, pause, skip, park a thought, play music or talk to Pomo from any app.
- **Twenty themes (eleven light, nine dark) and twenty-one outfits.** Pick your colors and dress Pomo up, or let Pomo dress for what you're doing; four outfits are earned in the focus garden and three with daily quests.
- **Answer your coding agent from Pomo.** See its exact message, answer Claude's questions, approve requests, and reply when it finishes a turn.
- **Things to play with.** Pet Pomo, feed treats you earn by focusing, and play Petal Catch, Mochi Stack, Memory Match or Typing Race on your break.
- **Music controls.** See what's playing on Spotify, YouTube or any other player, and play, pause or skip it from Pomo. Pomo puts on headphones and listens along.
- **Dashboard.** KPIs, charts, quests and badges, your agents' activity, a session log and CSV export.
- **Keeps an eye on your coding agents.** Claude Code, OpenAI's Codex CLI and Google's Gemini CLI: each gets its own little mochi next to Pomo that naps, sweats, puts a hand up or waves, so you see at a glance when one is working, done, or needs you. When one changes files, Pomo suggests reviewing them as your next focus task.
- **Ask Pomo, with the AI you like.** Claude, ChatGPT, Gemini, Grok or anything on OpenRouter, with your own key and your choice of model, to plan your work into pomodoros or look back at your week.
- **Runs on startup** if you want it to: one switch in *Settings > General*.

<div align="center"><img src="docs/popup.png" alt="The card when a focus session ends: what's next in the plan, agent news held during focus, a new outfit, How was that? with three Pomo faces, and Breathe and Thoughts" width="328"></div>

## Two timer styles

**The island** (the default) hangs from the top edge of your screen, until you drag it somewhere else:

- **While a session runs**, it's a small pill with a mini Pomo and the countdown.
- **Hover it** and [the panel](#the-panel) grows out of it, with the timer, your controls and a **Notes** card: **Open notes** opens your notes, and the box above it takes a quick note for today's daily note. With the panel off (*Settings > General*), the island itself opens up instead, with the controls, the buttons, a progress bar, what your agents are doing and a **Notes** row: the Notes button opens your notes, and the box beside it takes a quick note (type, press Enter, and it goes into today's daily note; Esc lets it go).
- **Drag it** (press and hold on the pill, or on any empty part of the panel once it has opened, and move the mouse) along the edge to wherever suits you, or round a corner to the bottom, left or right edge; it never floats in the middle of the screen. On the left and right it stands up as a column, with Pomo on top and the minutes stacked over the seconds, and it opens away from the edge. It glides from one edge to the next, and stays where you leave it (on that screen, if you have more than one).
- **When nothing is running**, it stays put. Turn on *Tuck the island away when idle* in *Settings > Appearance* to shrink it to a thin sliver instead; hover the sliver on its edge to bring it back.

<div align="center"><img src="docs/island.png" alt="The island: compact while a session runs, and open on hover with the buttons and an agent status line" width="503"></div>

**The orb** floats in the bottom-right corner, just above the taskbar. Drag it anywhere. Hover it for the buttons: dashboard, Ask Pomo, timer style and settings along the top, and play, reset and skip below the time.

<div align="center"><img src="docs/orb.png" alt="The orb while focusing, on hover with its buttons, and when a session ends" width="760"></div>

### On the taskbar

Pomo also has a button on the Windows taskbar. While a session runs, the countdown fills it (green while it runs, yellow while it's paused), and its label counts down too. Hover it for a live picture of the timer with **reset**, **play/pause** and **skip** underneath, like a music player. When a coding agent needs you, a small "!" appears on the button. Click the button to bring the timer up.

<div align="center"><img src="docs/taskbar.png" alt="The taskbar preview: Pomo, 24:57 and Focus inside the progress ring, with reset, pause and skip buttons below" width="276"></div>

Prefer Pomo in the tray only? Turn off *Show Pomo on the taskbar* in *Settings > General*. *Close window* on the button hides it until Pomo next starts.

## Meet Pomo

Pomo is a soft matcha mochi with a sakura blossom who sits on your timer and keeps you company:

- Pomo watches your cursor when it's near, turning his face and leaning toward it, and glances at it now and then when it's far away. Rest your cursor on him and he gives you a slow, trusting blink.
- Pomo breathes (in a little quicker, out slower), blinks, and now and then sighs, wiggles or has a big stretch and a yawn. He stretches when a break starts and when he wakes up, and yawns before he dozes off.
- Pomo looks determined while you focus, relaxes with happy closed eyes on breaks, and sometimes does a little dance.
- Pomo bounces when the next session is ready and jumps for joy when you finish one. Reach your daily goal and there's confetti.
- Leave the timer idle for a few minutes and Pomo dozes off.
- Poke Pomo, and where you poke matters: a boop in the middle surprises him, his belly is ticklish, a bonk on the head squashes him, and a poke on the side tips him over. A few pokes in a row get you a grumpy face; keep going for a dizzy one.
- While your coding agents work, a little thought bubble appears over Pomo's head. When one needs you, it turns into a "!".

<div align="center"><img src="docs/pomo.png" alt="Pomo's moods: idle, focus, break, paused, ready, sleepy, happy, love, munch, ouch, grumpy, dizzy" width="760"></div>

<div align="center"><img src="docs/pomo_alive.png" alt="Pomo watching your cursor, a big stretch, a sleepy yawn, a sigh, a boop, tickled, poked on the side, and a bonk on the head" width="100%"></div>

Don't want a buddy? Turn off *Show Pomo* in *Settings > Appearance*.

## Play with Pomo

- **Pet:** rub your cursor back and forth over Pomo for hearts.
- **Twirl:** double-click Pomo.
- **Treats:** every finished focus session earns a dango (you can save up to 9). Click the dango next to Pomo to feed one.
- **Games:** click the petal next to Pomo (it shows on hover and during breaks), or *Games* on the panel's Pomo tab (right-click the timer), and pick one of four. Each keeps your best score. Open one during a focus session and Pomo will suggest saving it for your break.
  - **Petal Catch:** a 30-second round. Move Pomo with your mouse or the arrow keys to catch falling sakura petals. Golden petals are worth 3.
  - **Mochi Stack:** a mochi glides back and forth above a tower of mochis. Click (or press Space) to drop it onto the one below. Land it close and the tower grows; a dead-center drop is worth 2. Miss by more than half a mochi and it tumbles off. Each one glides a little faster.
  - **Memory Match:** sixteen cards, eight of Pomo's outfits in pairs. Turn two at a time and clear the board in as few moves as you can.
  - **Typing Race:** practice for typing and English. Type two or three everyday English sentences (or a run of useful words: *Tab* switches) as fast and as right as you can. Pomo runs along a track as you type, and a ghost runs at the pace of your best race. The clock starts with your first key. Speed counts only the letters you got right, and accuracy counts every key you pressed, fixed typos included. A typo stays in its own word, because space always moves on to the next one. After each race you see your speed, your accuracy and the words to practice. Below that, your last 10 races are compared with the 10 before, with a line of your recent races (hover a point for its day).

<div align="center"><img src="docs/games.png" alt="The games picker, a seven-mochi tower in Mochi Stack, and Memory Match with three pairs found" width="100%"></div>

<div align="center"><img src="docs/game.png" alt="Petal Catch: the start screen, and a round in progress" width="620"></div>

<div align="center"><img src="docs/typing_race.png" alt="Typing Race: the games picker with four games, a race with two typos marked in red, and the results with the words to practice and a trend of recent races" width="100%"></div>

## Listen along

Playing music on Spotify, YouTube in your browser, or any app that shows up in Windows' media controls? Pomo shows what's playing and lets you control it without leaving your focus.

<div align="center"><img src="docs/music_island.png" alt="The island with a now-playing row: the cover, the song and artist, and previous, pause and next buttons, while Pomo wears headphones" width="503"></div>

- **On the island,** a now-playing row appears under the timer, with the cover, the song, and previous, play/pause and next.
- **On the orb,** a little music badge sits on the rim, with dancing bars while a song plays. Click it for a mini player.
- **On the panel's Music tab,** with the cover and the same controls.
- **Pomo listens too.** While music plays, Pomo puts on headphones (under any hat), sways along, and little notes float up. A new song gets a happy bop.
- **Songs left.** During a focus session the music shows roughly how many songs are left until your break.
- **Music follows the timer** (off unless you turn it on in *Settings > General*): your music plays while you focus and pauses on breaks.

<div align="center"><img src="docs/music_orb.png" alt="The mini player next to the orb: cover, song, play and skip buttons, and Pomo listening with headphones" width="684"></div>

Pomo reads what's playing through Windows' own media controls, and nothing leaves your PC. Turn either part off in *Settings > General*.

### Focus sounds

No music app needed: Pomo has its own focus sounds. Pick one with the headphones button beside Pomo on the island (or on the orb's rim), on the panel's Music tab, or in *Settings > General*:

- **Rain:** a recording of steady, relaxing rain, in stereo.
- **Café murmur:** a recording of a café: soft chatter and the clink of cups.
- **Brown noise:** deep and even, to cover a noisy room.
- **Lo-fi loop:** a soft eight-bar loop, with a lazy beat and a little vinyl crackle.

A sound you pick plays on a loop until you pick *Off*, with no gap or click where it starts over. Prefer silence on your breaks? Turn on *Only while I focus* and it plays during focus sessions and fades out for breaks. Pomo puts on headphones and listens along.

Rain and café come with Pomo. The first time you play one, Pomo prepares it as a seamless loop (under a second, using Windows' own audio decoder) and keeps it in its cache folder; on a PC that can't decode MP3, Pomo makes a synthesized version instead. Brown noise and the lo-fi loop are synthesized on your PC. Nothing is downloaded, and the sounds play alongside your alert sounds without touching your system volume.

<div align="center"><img src="docs/sounds.png" alt="The island with Pomo in headphones while rain plays, the headphones button beside him, and the focus sounds menu with Rain picked" width="750"></div>

## Pomo helps you focus

### Learns what works for you

When a focus session ends, the card asks *How was that?* with three Pomo faces: tough, okay and great. After a few answers, Pomo compares your session lengths and times of day. When another length clearly suits you better, it suggests switching (at most once a week). A session you stop early counts as a tough one.

<div align="center"><img src="docs/learn.png" alt="How was that? with three Pomo faces on the session card, and a tip: your 40-minute sessions go best, try 40-minute focus sessions?" width="746"></div>

### A gentle distraction check-in

This is off unless you turn on *Notice distracting apps and sites* in *Settings > Focus*. Then, during a focus session, Pomo notices when something on your list (YouTube, Reddit, Netflix and so on) has been in front for 20 seconds. You get a long side-eye and a quiet *Psst... YouTube?* card. Nothing is blocked, and *It's for work* takes that one off your list. The dashboard shows your focus score and where your focus time went.

Pomo only looks at which app is in front, plus the site name in a browser's title, never at what's in the window. It keeps app names and minutes on your PC.

<div align="center"><img src="docs/sideeye.png" alt="Pomo giving a side-eye from the island" width="503"></div>

### Away from the PC

The timer never stops on its own, not even when you step away. If the keyboard and mouse have been still for 5 minutes during a focus session, Pomo just notices. When you're back, a card says how long you were gone: *It was focus time* if you were reading or thinking, or *Take it off* to put that time back on the clock so it doesn't count. The timer runs on either way. Change the wait, or turn it off, in *Settings > Focus*.

<div align="center"><img src="docs/presence.png" alt="The Psst... YouTube? card, and the Welcome back card after being away" width="746"></div>

### A little cheer

Pomo cheers you on during a focus session, gently: at halfway, with 5 minutes left and in the last minute, he gives a small hop and says a few warm words (*Halfway through Thesis!*, *5 minutes to go. Finish strong!*) in a little bubble beside the timer. It fades after a few seconds, makes no sound, and clicks go straight through it. Short sessions get fewer cheers, and Pomo stays quiet while a card is on screen. Turn it off with *During focus* in *Settings > Focus*.

<div align="center"><img src="docs/cheer.png" alt="Halfway through Thesis! in a bubble under the island" width="543"></div>

### Where was I?

When a break ends, the card tells you where you left off:

- **your task**,
- **the window you were working in** (say, *VS Code · pomo* or *Word · Thesis draft*),
- **what your coding agents did while you were away** (*api finished and changed 4 files, web is waiting for you*),
- **your parked thoughts**, and a review your agent left you, if there is one.

Your focus session has already started by then, so **Back to VS Code** just brings that window back to the front. You get the same card if you skip a break. Turn it off with *When a break ends* in *Settings > Focus*.

### Sessions named after your project

Start a focus session without a task and Pomo looks at the editor you were just in: the project open there and its git branch. It asks *Working on pomo?*, and one click names the session *pomo* (or *pomo · fix-login* away from the main branch), so the dashboard's *Top tasks* shows your focus per project without any typing. *Always, without asking* names them for you from then on; set it back in *Settings > Focus*.

It works with VS Code and the editors built on it (Cursor, Windsurf, VSCodium...), JetBrains IDEs, Visual Studio and Sublime Text, and with a terminal that shows its folder in the title. Pomo matches the window title to folders your editor recently opened and folders your coding agents work in, then reads the branch from the repository's `.git/HEAD`. The project also appears first in *Set task*.

Window titles stay in memory: Pomo never writes them down.

<div align="center"><img src="docs/recap.png" alt="Where was I? with the task, VS Code · pomo, agent news, a parked thought and a review waiting, and Working on pomo? offering to name the session pomo · quests" width="728"></div>

### Park a thought

Something pops into your head mid-focus? Press **Ctrl+Alt+Shift+N** from any app, type it and press Enter, and you're back to work. Parked thoughts wait for you on the break card and under *Thoughts* on the panel's Pomo tab. There you can tick them off, or have Ask Pomo turn them into a plan.

<div align="center"><img src="docs/thoughts.png" alt="The Park a thought box, and the Parked thoughts window" width="760"></div>

### Breathe with Pomo

When a break starts, the card offers *Breathe*. Pomo guides you through about a minute and a half of rest: four rounds of box breathing (in for 4 seconds, hold, out, hold) while Pomo inflates and deflates, 20 seconds to rest your eyes on something far away, and a stretch. It's also on the panel's Pomo tab.

<div align="center"><img src="docs/breathe.png" alt="Breathe with Pomo: breathe in, breathe out, and rest your eyes" width="760"></div>

### Quiet focus

During a focus session, Pomo holds its own alerts that can wait, like an agent finishing or waiting for you, and shows them together when your break starts. Permission requests still come through right away.

Windows doesn't let apps switch on its own Focus or Do not disturb (that API is limited to apps Microsoft approves), so this is Pomo keeping itself quiet. It can't silence other apps.

### Global shortcuts

| Shortcut | Does |
|---|---|
| **Ctrl+Alt+Shift+P** | Start or pause the timer |
| **Ctrl+Alt+Shift+K** | Skip to the next session |
| **Ctrl+Alt+Shift+N** | Park a thought |
| **Ctrl+Alt+Shift+M** | Play or pause music |
| **Ctrl+Alt+Shift+H** | Show or hide the timer |
| **Ctrl+Alt+Shift+Space** (hold) | Talk to Pomo: speak while you hold it, let go to ask |

They work from any app. Change or turn them off in *Settings > Shortcuts*.

## Study coach

For when the hard part isn't the timer, it's knowing what to study, starting, and believing you can.

### My path

Not sure which direction to take, or what to study next? Click **My path** in Ask Pomo (or *My path* on the panel's Pomo tab). Pomo asks a few short questions (what you study, what you want it to lead to, how much time you have), then makes a path: one goal to try for 8 weeks, as an experiment you can change, in milestones of concrete steps that each take one to three pomodoros.

- **Today's step is always ready.** Start a focus session without a task and today's step becomes it. The dashboard and the panel's Pomo tab show it too.
- **Pomodoros add up.** Each finished session on a step counts toward it. Once you've given it the time you planned, the card asks *Is it done?* with a **Step done** button, and the next step takes over.
- **Make it yours.** In the My path window, tick steps off, double-click to rename, and right-click to start a step, change how many pomodoros it takes, add or delete steps and milestones. Tell Ask Pomo "I finished the SQL basics" and it ticks that off for you.
- **Decide again at the end.** When the weeks are up, Pomo asks whether to keep going for a few more weeks, or to look back with Ask Pomo and maybe change direction.

<div align="center"><img src="docs/study.png" alt="The My path window with today's step and every milestone, the morning card offering to start today's step with 10 minutes, and a session card asking if the step is done" width="100%"></div>

### Start small

Can't get yourself to start? **Just 10 minutes** starts a short focus session. When it ends, the card says *You started!* and offers to keep going for a full pomodoro on the same task. Starting is the hard part; this makes it small. Each morning a card shows today's step, your streak, and a nudge to put your phone in another room, with **Start 10 minutes** right there. Change the length, or turn the morning card off, in *Settings > Focus*.

### Study log

In the evening, after a day with some focus, Pomo asks for two or three sentences in English about what you learned. Putting it in your own words helps you remember, and writing a little English every day, where a mistake costs nothing, builds confidence. With an AI key, **Save and check my English** gives you your text with minimal corrections, a few notes on why, and one thing you did well. The log and its streak are on the dashboard; the log stays on your PC and is only sent to your AI provider when you ask for a check.

Two daily quests go with it: *On the path* (finish a step) and *In my words* (write your log).

<div align="center"><img src="docs/studylog.png" alt="The study log: today's entry, and Pomo's notes on the English: a polished version, three fixes with why, and what went well" width="420"></div>

### Learn it for real

Interest grows from curiosity and from feeling capable. So each step on your path gets three small moments (with an AI key in Ask Pomo):

- **Curious first.** When a focus session starts on a step, Pomo asks one intriguing question the step will answer, and you can type a guess. Trying to answer before you learn helps you learn (the pretesting effect).
- **Teach Pomo.** When a step is done, the card offers **Teach Pomo** (or use *Study > Teach Pomo*). Explain it in a few sentences, as if to a friend; Pomo plays a curious beginner, asks one follow-up, and brings back your curious question and guess so you can answer it now. Explaining something is one of the best ways to understand it, and it's English practice too: it goes in your study log.
- **Review cards.** What you taught becomes three review cards. They come back after 1, 3, 7, 14 and 30 days, on the morning card and in *Study > Review cards*: the question, then the answer, then **Got it** or **Not yet** (a miss comes back tomorrow). Remembering beats re-reading, and getting them right is how "I'm bad at this" becomes "I get this". Add your own cards there too, with or without an AI key.

Turn the learning loop off in *Settings > Focus*. With it on, starting a session on a step sends your goal and the step's name to your AI provider (for the curious question); what you teach is sent when you click **Teach**.

<div align="center"><img src="docs/learning.png" alt="Curious first with a question about loops; Teach Pomo with the explanation, Pomo's follow-up and three review cards; and a review card with its answer" width="100%"></div>

### Train your focus

- **Focus ladder** (*Settings > Focus*). Sessions start short, 10 minutes by default. Three clean sessions in a row add 5 minutes, up to your goal; two stopped early take 5 off. The card tells you when you level up, and the dashboard shows how close the next rung is.
- **Ride the urge.** When you want to play instead, click **Ride the urge** on the lock card (or *Study > Ride the urge*, or before powering down Ultra focus). For 90 seconds, Pomo breathes with you (in for 4, out for 6) while a wave shows the urge rising, peaking and passing. Then **Back to work** brings your work window back. The dashboard counts the urges you rode out.
- **Study with Pomo.** While you focus, Pomo reads his own little book beside your timer, eyes moving along the lines and a page turning now and then, so you never study alone. Turn it off in *Settings > Focus*.

<div align="center"><img src="docs/focus_training.png" alt="Pomo reading his book on the island during focus; Ride the urge with Pomo breathing and the urge's wave; and a session card saying the focus ladder levelled up to 15 minutes" width="100%"></div>

### Your path as a game

Games show progress all the time; studying almost never does. So Pomo does.

- **XP and levels.** Focus earns 1 XP a minute, a finished step 50, teaching Pomo 20 and a review card you get right 3. Levels take a little longer each time, with ranks from Sprout to Apprentice, Explorer, Scholar, Expert, Sage and Legend. The session card shows what you earned and how far the next level is, and levelling up gets confetti. Your first XP counts the focus you've already done.
- **Skill tree** (*Study > Skill tree*, the **Skill tree** button in My path and on the dashboard, or on the card when you finish a step). Your path climbs from the bottom to your goal at the top: done steps glow green with a check, today's step pulses with Pomo standing beside it, and the rest wait with a lock. Each step you finish unlocks with a burst of petals the next time you look. Click a step to start it, or to teach Pomo one you've finished.
- **Big picture** (*Study > Big picture*, or the tab next to the skill tree). Your milestones as islands along a road, with Pomo sitting on today's step. With an AI key, Pomo draws how your steps connect: a short summary of the path, what each step lets you do, and arrows between steps that help each other ("pandas groupby is the same idea as GROUP BY"). Click a step to see what it builds on and what it leads to. It's drawn once and kept; **Redraw** after you change your path. Drawing it sends your goal and your milestones' and steps' names to your AI provider.
- **Focus wallpaper** (*Settings > Focus*, off unless you turn it on). When a focus session starts, your desktop wallpaper becomes a calm landscape in your theme's colors (a soft dawn, or a moonlit night on dark themes), with nothing written on it. There are thirteen scenes: misty hills, a mountain lake, a quiet sea, a pine forest, desert dunes, the northern lights, a city at dusk, a cherry blossom river, tea terraces, a bamboo grove, a snowy village, lavender fields and sky lanterns. Pick one, or leave it on **Change by itself**: each session starts with the next scene, and it moves on every 10 minutes of focus (or whatever you set, or once a session). When the session ends, a break starts or Pomo quits, each monitor gets its own wallpaper back. Pomo notes your wallpaper before changing anything, so if Pomo or your PC stops mid-session, it comes back the next time Pomo starts; if you pick a new wallpaper while focusing, that one stays. A slideshow or Windows Spotlight is left alone.

<div align="center"><img src="docs/skill_tree.png" alt="The skill tree at level 23, with Read a CSV unlocking in a burst of petals and Pomo beside today's step; and the big picture, with milestones as islands, arrows between connected steps and what Group and summarise leads to" width="100%"></div>

<div align="center"><img src="docs/focus_wallpaper.png" alt="The focus wallpaper's thirteen scenes in light and dark themes: misty hills, a mountain lake, a quiet sea by moonlight, a pine forest, desert dunes, the northern lights, a city at dusk, a cherry blossom river, tea terraces, a bamboo grove, a snowy village, lavender fields, sky lanterns at night, and a few of them again after dark" width="100%"></div>

### App lock

Easily pulled away by games? Turn on *App lock* in *Settings > Focus* and drag the apps to lock onto the list, from your desktop, the Start menu or a folder (or browse for them). During a focus session, when a locked app comes to the front, Pomo puts it away and shows a card: **Back to work** brings your work window back, or **Close** it. You can unlock it until your break, but only after a 10-second wait, so it's a decision rather than a reflex. Choose *Close them instead of putting them away* to be strict. The break card tells you how many times the lock kept them away.

Only an administrator can stop a program from starting at all, and Pomo never asks for admin rights, so the lock works on the app in front, during focus sessions only.

<div align="center"><img src="docs/applock.png" alt="The lock card: Valorant is locked, with Back to work, Close Valorant and Unlock until my break; and its Ultra focus version" width="760"></div>

### Ultra focus

For the days you need to go all in. Click the lightning button beside Pomo (on the island, or on the orb's rim), or the lightning button at the top of the panel. Pomo asks which apps to block: drag them in from your desktop, the Start menu or a folder (shortcuts work, including Steam and Epic game shortcuts), and the ones you picked last time are already there. Then he powers up in the middle of your screen: a trembling charge, a flash, a tall flame of layered golden spikes with bangs over his forehead, fire in his eyes, a glowing golden aura and white lightning crackling around him, with **ULTRA FOCUS** across the bottom (and a power-up sound, if your alert sounds are on). A focus session starts at the burst, unless you untick it.

While Ultra focus is on, Pomo keeps the look on your timer and the apps you picked stay blocked the whole time, breaks included. There's no quick unlock: to get them back, power down, which takes a 10-second wait so it's a decision rather than a reflex. Ultra focus stays on if Pomo restarts. The timer says **ULTRA FOCUS** instead of FOCUS, with a gold dot.

<div align="center"><img src="docs/ultra_transform.png" alt="Pomo's power-up, frame by frame: straining as the aura charges, a flash, the golden hair bursting up, then the steady glow with lightning" width="100%"></div>

<div align="center"><img src="docs/ultra.png" alt="Go Ultra: the apps dragged in to block; the transformation with ULTRA FOCUS; and the island in Ultra focus" width="100%"></div>

## Habits and ranks

Keep the habits you care about (the gym, reading, calling home, no fast food) and earn a rank for it, the way ranked games do. Open the tracker by clicking the medal on your timer, or from the panel's Habits tab.

- **Your habits, month by month.** Give each habit a monthly goal: on how many days of the month you want to do it (31 means every day). The tracker shows the month as a grid, like a habit tracker spreadsheet: a row per habit with its goal, a box per day, each habit's progress toward its goal, the habits done each day, and a success rate with its verdict, from *Excellent* to *Start again*. Tick today's habits as you do them, in the grid or right on the panel's Habits tab. Yesterday stays open for what you forgot to tick; older days are final.
- **Import from Excel.** Already track your habits in a spreadsheet? *Import from Excel* reads its HABIT and GOAL columns (TemplateLab's monthly habit tracker works as it is).
- **Every day is a ranked match.** Your daily target is what your monthly goals add up to per day, or a number you pick. Reach it for **+30** points, at least half of it for **+15**; less than half costs **30**. The day counts once it's over, and the next morning Pomo tells you how it went and what it did to your rank. If you're short of the target in the evening, a reminder asks if you did more (set its time in *Settings > Focus*).
- **Eight medals, five stars each.** 150 points earn a star (five perfect days), and five stars earn the next medal: Rookie, Squire, Knight, Paladin, Champion, Mythic, Celestial and Eternal, each a little grander, with spikes, then wings, a crown and finally flames. Eternal counts up instead of earning stars. Miss days and you slide back down, star by star.
- **On your timer.** The orb wears your medal under its face, with a 40% arc around the bottom that fills toward your next star. The island shows a small medal with its own arc, and a rank row with today's habits when it opens. Today's match shows on the arc as it happens: a lighter stretch for the points you're about to earn, a red one for the points at risk. Changing a goal or your daily target later never rewrites days that are already over.

The ladder is inspired by competitive games' ranked medals; the names and the art are Pomo's own. Turn the rank off on the timer in *Settings > Focus*.

<div align="center"><img src="docs/rank.png" alt="The orb wearing three ranks: Knight 4 with today's +30 as a lighter stretch at the start of its arc, Champion 3 with the end of its fill red because today's points are at risk, and Eternal 5 a third of the way to Eternal 6; and the island, compact with a little medal and open with the rank row: Squire 4, 45 to Squire 5, Today 6/8, +15 so far" width="100%"></div>

<div align="center"><img src="docs/habits.png" alt="The habit tracker: Squire 4 with 1,305 points, the ladder of medals, and November as a grid of ten habits with their goals, ticks, progress, habits done each day and the points each day earned" width="100%"></div>

<div align="center"><img src="docs/medals.png" alt="The eight medals: Rookie from 0 points, Squire from 750, Knight from 1,500, Paladin from 2,250, Champion from 3,000, Mythic from 3,750, Celestial from 4,500 and Eternal from 5,250" width="100%"></div>

## Notes

A place to write down what you learn, linked like a little wiki. Open it with the **Notes** button on the open island (the notebook button on the orb), or from the panel's Notes tab. The box beside the island's Notes button adds a line to today's daily note without opening anything.

- **Plain Markdown files.** Each note is a `.md` file in your notes folder, *Documents\Pomo Notes* unless you pick another with **Change…** (an Obsidian vault works). Obsidian, VS Code or Notepad open the same files, and Pomo picks up changes made there.
- **Formats as you type.** Headings grow, **bold**, *italic*, ~~strikethrough~~, ==highlights==, `code`, lists and checkboxes show as you write them, with their marks faded. Lists carry on when you press Enter; Ctrl+Enter ticks a checkbox; Ctrl+B, Ctrl+I and Ctrl+Shift+X format the selection.
- **Links and tags.** Type `[[` and Pomo suggests your notes. Ctrl+click a link to open it, even before the note exists: that starts it. The side panel lists the notes that link to this one, and the ones it links to. `#tags` gather notes, and search (Ctrl+P) finds words or a `#tag`. Rename a note and the links to it follow.
- **Graph.** Your notes as bubbles and your links as lines, with Pomo sitting on the note you have open. Drag to move things around, scroll to zoom, click a bubble to open it. Dashed bubbles are notes you've linked to but haven't written yet.
- **Study notes.** *Notes > Note for today's step* opens a note for the step you're on (in *Study/*, linked to its milestone and goal), and *Note for (your task)* one for the task (in *Tasks/*).
- **A daily note.** Pomo keeps today's focus sessions (what you worked on, for how long, how it felt) and parked thoughts in *Daily/2026-11-26.md* and so on, between two comment lines it never strays outside of, so the rest of the note is yours. Turn it off with *Daily note* in the notes window.

Deleting a note moves it to the *.trash* folder inside your notes folder, so it can come back.

<div align="center"><img src="docs/notes.png" alt="The notes window: the list of notes and tags, a note on SQL basics formatted as you type, and the notes it links to and from" width="100%"></div>

<div align="center"><img src="docs/notes_graph.png" alt="The graph: notes as bubbles linked by lines, Pomo on SQL basics, and dashed bubbles for notes not written yet" width="100%"></div>

## Sticky notes

Little notes for your screen. The sticky-note button on the timer (beside Pomo on the island, on the orb's rim) makes one by your mouse, and once you have some it also shows or hides them all; so does the Sticky notes card on the panel's Notes tab. The **+** on a note makes another beside it.

- **Anywhere.** Drag one by its top strip, resize it from the corner, and pin it above other windows if you like. Each remembers where it was, and they all come back when Pomo starts.
- **In your theme.** Each takes your theme's focus, break or long-break color, or plain paper, and changes with your theme.
- **Bullets and strikethrough.** Type `- ` to start a list, or use the buttons along the bottom: bullets (Ctrl+Shift+L), strikethrough (Ctrl+T) and bold (Ctrl+B). Tab indents a bullet.
- **Checklists.** Type `[] ` to start one, or use the checklist button (Ctrl+Shift+C). Click a box, or press Ctrl+Enter, to tick it: done items fade and get crossed out. They're saved as `- [ ]` and `- [x]`, like any Markdown checklist.
- **Reminders.** The bell at the top sets one: in 15 minutes, in an hour, this evening at 6 PM, tomorrow morning at 9, or a day and time you pick. When it's time, the note jumps to the front and bounces, Pomo hops and says what it's about, and you get a ding and a Windows notification. It bounces again a minute later, twice, until you click it. If the PC was off at that time, it goes off as a missed reminder when Pomo starts. The time shows at the bottom of the note (click it to change or remove it), and the sticky-notes menu lists what's coming up.
- **Put away, not lost.** × hides a note; *Show all* in the menu brings them back. The bin deletes it (after asking, if it has anything in it).
- **Still there after a restart.** Each note is saved as you type (and again as Windows shuts down), and they all come back, where you left them, whenever Pomo starts. With your first sticky note, Pomo offers to start with Windows, so they're on screen after every restart; you can also turn on *On startup* on the panel's Pomo tab.

<div align="center"><img src="docs/stickies.png" alt="Sticky notes in a light and a dark theme, with checklists, one with a reminder at 6:00 PM and one ringing now" width="620"></div>

## Diagrams and mind maps

Two ways to draw out what you're learning or planning, both on the **Draw** card of the panel's Notes tab. Everything you make is saved as a plain Markdown note, so it's searchable, linkable and opens in Obsidian too.

### Mermaid diagrams

Type [Mermaid](https://mermaid.js.org) code on the left and the diagram draws itself on the right as you type, in your theme's colors. It works offline: Pomo draws it all itself.

- **Flowcharts, sequence diagrams, state diagrams, pie charts and mind maps.** Start from one of the *Templates*, or paste in code from anywhere. Flowcharts get every node shape, arrow and subgraph, and sequence diagrams their loops, notes and activations. The code side has line numbers and colors, and Tab indents. (Class diagrams and Gantt charts aren't drawn yet.)
- **Mistakes are pointed out kindly.** If a line doesn't make sense, the diagram keeps its last good drawing and tells you which line to look at.
- **Kept as a note.** Save (Ctrl+S) puts it in the *Diagrams* folder of your notes as a Mermaid block, which GitHub, Obsidian and Notion draw too, and *Open* brings any of them back. What you're typing is kept as a draft until you save, even if Pomo closes.
- **Take it anywhere.** *Export PNG* or *Export SVG* saves a picture, and *Copy image* puts one on the clipboard to paste into a chat or a doc. Ctrl+wheel zooms and dragging moves the diagram around.

<div align="center"><img src="docs/diagrams.png" alt="The diagram builder: Mermaid code for a morning routine flowchart on the left, and the flowchart drawn on the right, from Wake up through Coffee or tea to Focus" width="100%"></div>

### Mind maps

Your main idea sits in the middle, and its branches spread out to the left and right, each in its own pastel color.

- **Keyboard first.** Tab adds an idea under the one you picked, Enter adds one beside it, and you just start typing to name it. F2 or a double-click renames it, Delete removes it with everything under it, Space folds a branch away, the arrow keys move around and Alt+Up or Alt+Down reorders.
- **Drag to rearrange.** Drag an idea onto another to move it there, with everything under it. Drag the empty space to look around, Ctrl+wheel zooms and Ctrl+0 fits the whole map.
- **Undo anything.** Ctrl+Z and Ctrl+Y, even after New or Open.
- **Kept as a note.** Save (Ctrl+S) puts the map in the *Mind maps* folder of your notes as a bulleted outline. Any note with a bulleted outline (or a Mermaid mindmap) opens as a map. What you're working on is kept as a draft until you save, even if Pomo closes.
- **Share it.** *Export PNG* saves a picture of the map, and *Copy as Mermaid* copies it as a Mermaid mindmap for GitHub, Notion or Obsidian.

<div align="center"><img src="docs/mind_map.png" alt="A mind map of SQL: the main idea in the middle, with Basics, Joins, Indexes and Practice branching out in pink, blue, yellow and green, and the ideas under each" width="100%"></div>

## The panel

Rest the mouse on the island for a moment, or click it, and a wide panel grows out of its edge of the screen like a notch opening up (down from the top, up from the bottom, or in from a side). With the orb, click its face (away from Pomo and the buttons) and the panel opens beside it. It closes when the mouse leaves it, unless you pin it, you're typing in it, or a menu is open; Esc closes it too. Turn it off in *Settings > General* to have the island open up the classic way.

<div align="center"><img src="docs/panel.png" alt="The panel dropped down from the island, on Home: the timer with Pomo, the clock with the weather, quick controls for volume, brightness and speakers, and a quick note" width="100%"></div>

**Right-click the timer** and the panel opens straight on the **Pomo** tab, with everything that used to hide in a long right-click menu laid out as buttons. Counts sit in little bubbles (3 parked thoughts, 5 cards to review, 2/3 quests), toggles light up when they're on, and every theme is a swatch: click one and the whole app changes. Right-click again and it tucks away.

<div align="center"><img src="docs/pomo_tab.png" alt="The panel's Pomo tab: Talk to Pomo, Study, Play and rest, Look with twenty theme swatches, an outfit picker, island or orb and the daily goal, and the app's own buttons" width="100%"></div>

Along the top: the tabs, the date and time, and quick buttons for Ultra focus, a new sticky note, pinning the panel, the dashboard and settings. Tabs that don't fit sit under **More**, and the panel opens on the tab you used last.

| Tab | What's on it |
|---|---|
| Home | The timer with Pomo, the clock and today's weather, quick controls (volume, brightness, speakers, lock, Ultra focus, mic, screenshot, a sticky note, focus sounds) and a Notes card: a quick note, and **Open notes** for your notes |
| Pomo | Everything that used to be in the right-click menu, as buttons: Ask Pomo, Talk, Park a thought and your parked thoughts; Study (today's step, my path, skill tree, big picture, study log, Teach Pomo, review cards, ride the urge, the step's note); Games, Breathe, Pomo's room and today's quests; every theme as a swatch, Pomo's outfit, island or orb, and the daily goal; updates, run on startup, hide the timer and quit |
| Timer | The timer, focus, short break or long break (switching keeps a running timer running), +1, +5, +10 and -1 minute, *just 10 minutes*, your plan (skip to the next task, clear it, your task's note) and today's pomodoros |
| Notes | **Open notes**, a quick note (Ctrl+Enter adds it to today's daily note, or make it a sticky note), recent notes, your sticky notes, and Draw: the [diagram and mind map builders](#diagrams-and-mind-maps) |
| Music | What's playing, with its cover and controls, and the focus sounds |
| Agents | Your coding agents, working, waiting or done, and the changes waiting for your review |
| Habits | Your rank, today's step and today's habits to tick |
| Calendar | Your month, each day tinted by how much you focused; a day's sessions and reminders, and its daily note; and the weather for your city |
| Gaming | Live FPS, GPU, CPU and memory with the last minute charted (see [Gaming mode](#gaming-mode)) |
| System | Volume and mute, which speakers or headphones play, brightness, Bluetooth devices, lock, screenshot and mic mute |
| Clipboard | What you've copied lately, text and pictures: click one to copy it again, pin the ones you keep using. Kept in memory only, never saved, and skipped for password managers |
| Shelf | Files and folders you drop on it, kept handy: drag them back out into any app, or open them. Dragging files onto the timer opens the Shelf for them |
| Launcher | Apps you pin by dropping their shortcuts on it, one click to start |
| Docs | Your recent documents, newest first, with a filter |

**Weather** comes from [Open-Meteo](https://open-meteo.com), free and with no account. Nothing is asked until you type your city in the Calendar tab; then Pomo looks the city up once, and fetches its weather about every half hour.

## Gaming mode

When a game has been in front for a few seconds, the timer turns into what matters while you play. The island's pill reads like *144 FPS · GPU 87% 71° · CPU 42% 68°*; the orb shows FPS big in the middle, its ring filled to how busy the GPU is, and GPU and CPU below. Temperatures worth a glance turn red. There are no timers, Pomo puts his headset on, and the panel opens on the Gaming tab, with the last minute of each reading charted.

- **Which games:** apps from Steam, Epic, Riot, GOG, Xbox, EA, Ubisoft and Battle.net folders, and anything running fullscreen that works the GPU hard. Browsers, video players, Office and the like never count. *Not a game* in the Gaming tab remembers an app that isn't one; *Gaming mode now* turns it on by hand, and *Leave gaming mode* turns it off.
- **Never during a focus session:** a game then is a distraction, and the check-in and app lock look after it. Gaming mode ends a little while after you leave the game, so a quick alt-tab doesn't end it.
- **What it reads, without admin rights:** CPU and GPU use, memory and graphics memory from Windows, and the GPU temperature where the driver shares it (most dedicated NVIDIA and AMD cards). Windows doesn't share the CPU temperature with apps on most PCs, but Pomo reads it from [HWiNFO](https://www.hwinfo.com) when that runs with *Shared Memory Support* on.
- **FPS:** with RivaTuner Statistics Server running (it comes with MSI Afterburner), Pomo reads FPS from it. Otherwise click **Turn on FPS** in the Gaming tab: Pomo uses Intel's [PresentMon](https://github.com/GameTechDev/PresentMon) (MIT licence, included), which needs Windows to let you read graphics events. That takes one administrator prompt, adding you to Windows' *Performance Log Users* group, and a sign-out. Pomo never asks for it on its own.

<div align="center"><img src="docs/gaming_timer.png" alt="Gaming mode on the island and the orb in a light and a dark theme: 144 FPS, GPU 87% at 82 degrees in red, CPU 42% at 68 degrees" width="100%"></div>

<div align="center"><img src="docs/gaming.png" alt="The Gaming tab: FPS, GPU, CPU and memory with the last minute charted under each, and the game" width="100%"></div>

All of it stays on your PC. Turn gaming mode off with *Switch to gaming mode when I play* in *Settings > General*, or the switch on the Gaming tab.

## Focus garden

Every finished pomodoro grows a sakura tree on your dashboard. It goes from a sprout to a grand sakura over your first 250 pomodoros, with one blossom for each pomodoro in the range you're viewing. Milestones unlock new outfits for Pomo: cat ears at 10 pomodoros, a flower crown at 25, a graduation cap at 50 and a wizard hat at 100.

<div align="center"><img src="docs/garden.png" alt="The focus garden: a sakura tree in bloom" width="460"></div>

## Daily quests and badges

Each morning Pomo picks three small quests for the day, from the ones that fit how you use it (no agent quests if you don't use coding agents, no early-bird quest after 9). For example:

| Quest | Goal |
|---|---|
| Early bird | Finish 2 pomodoros before 10 AM |
| Laser focus | Finish a whole session with no pauses or distractions |
| Hat trick | Finish 3 pomodoros in a row, none stopped early |
| Deep dive | Finish a focus session of 45 minutes or more |
| Parking pro | Park 2 stray thoughts instead of chasing them |
| Playtime | Play a mini game on a break |
| Code reviewer | Finish a focus session reviewing your agent's changes |
| Perfect timing | Take a break while a coding agent works |

There are fifteen in all. Each one you finish earns its badge (badges count up when you earn them again), and finishing all three in a day earns *Perfect day*. Quests also unlock outfits: a star clip at 5 quests, bunny ears at 15 and a strawberry hat at 30.

Pomo tells you when you finish one, on your break card if you're mid-session. Today's quests are under the star on the panel's Pomo tab, and the dashboard shows them with your badge shelf. Turn them off in *Settings > Focus*.

<div align="center"><img src="docs/quests.png" alt="Today's quests: Hat trick and Parking pro done, Cozy vibes at 0 of 1; and the badge shelf with earned badges in color" width="100%"></div>

## Pomo's room

Pomo has a room on the dashboard. It starts with a cushion and a rug under a window, and fills up as you go: focus hours, daily quests and Perfect days each earn something new.

| Earned with | Items (and what it takes) |
|---|---|
| Focus hours | Succulent (1), Little desk (3), Wall clock (5), String lights (10), Bookshelf (15), Monstera (25), Sakura curtains (35), Bean bag (50), Floor lamp (70), Study desk (100), Sakura bonsai (150), Cloud sofa (200) |
| Daily quests | Sakura print (3), Heart rug (10), Trophy shelf (20), Fish bowl (40) |
| Perfect days | Starry curtains (3), Sleepy cat (7) |

A new item moves straight in, and the card at the end of your session says so (*See room* takes you there). Click any spot in the room to swap what's there for something else you've earned, or leave it empty, and click Pomo to poke him. *Room items* shows what's next to earn and everything so far.

The room keeps time with you. The window goes from sunrise to blue sky to sunset to stars, the string lights and lamps glow in the evening, and Pomo dozes off late at night. The wall clock shows the real time, and the trophy shelf shows your top badges. Open the room from the dashboard or with *Room* on the panel's Pomo tab.

<div align="center"><img src="docs/room.png" alt="Pomo's room in the early evening: string lights, a wall clock, a study desk with a lamp, a window with starry curtains, Pomo on a cloud sofa, a floor lamp, a trophy shelf and a sakura bonsai; and Room items with the fish bowl and sleepy cat up next" width="100%"></div>

## Themes and outfits

Pick a theme by clicking its swatch on the panel's Pomo tab, or in *Settings > Appearance*. There are twenty: **Matcha** (the default), **Sakura**, **Lavender**, **Peach**, **Mint**, **Lemon**, **Sky**, **Coral**, **Hojicha**, **Earl Grey** and **Cotton Candy** are light; **Cocoa**, **Blueberry**, **Plum**, **Forest**, **Rosewood**, **Midnight**, **Ink**, **Deep Sea** and **Pumpkin** are dark. Every theme keeps its text easy to read and its charts clear: the colors are checked for contrast, and each heat map steps evenly from light to dark.

<div align="center"><img src="docs/themes.png" alt="The orb in all twenty themes: Matcha, Sakura, Lavender, Peach, Mint, Lemon, Sky, Coral, Hojicha, Earl Grey, Cotton Candy, Cocoa, Blueberry, Plum, Forest, Rosewood, Midnight, Ink, Deep Sea and Pumpkin" width="100%"></div>

Pomo has twenty-one outfits. Four are earned in the [focus garden](#focus-garden) (the number is the pomodoros it takes) and three with [daily quests](#daily-quests-and-badges). Choose one with the outfit button on the panel's Pomo tab, or under *Pomo's outfit* in *Settings > Appearance*.

<div align="center"><img src="docs/wardrobe.png" alt="All twenty-one outfits, from the sakura blossom to the strawberry hat" width="100%"></div>

**Pomo dresses for what you're doing.** A sweatband while you focus, a sun hat on breaks, a hard hat while your agents work, headphones when music plays, a beret in Ask Pomo, glasses on the dashboard, a party hat in Petal Catch and a nightcap when the timer's been idle a while. Your own pick shows the rest of the time. Turn it off in *Settings > Appearance* to keep one outfit on.

<div align="center"><img src="docs/dressup.png" alt="Pomo dressed for focusing, a break, agents working, music, Ask Pomo, the dashboard, Petal Catch and dozing off" width="660"></div>

## Keep an eye on your coding agents

Pomo can watch your [Claude Code](https://code.claude.com), [Codex CLI](https://github.com/openai/codex) and [Gemini CLI](https://github.com/google-gemini/gemini-cli) sessions, so you can stay in your focus session and still know when an agent needs you.

<div align="center"><img src="docs/agents.png" alt="Pomo with a thought bubble while an agent works, and an approval card with Allow, Deny and In terminal" width="662"></div>

**Connect it once:** open *Settings > Agents* and click **Connect Claude Code**. Pomo adds its hooks to `%USERPROFILE%\.claude\settings.json`. Your other settings are kept, and a backup is saved next to the file the first time. New Claude Code sessions pick it up.

What you get:

- **A mochi for every agent.** Each agent gets its own little mochi next to Pomo, in its own color (see [below](#a-mochi-for-every-agent)).
- **Live status.** Pomo's thought bubble while an agent works. The island and the panel's Agents tab show each session's project and what it is doing (for example *pomo: Editing app.py*).
- **Approvals from Pomo.** When Claude Code would ask for permission, a card shows the project and the exact command or file, with **Allow**, **Deny** and **In terminal**. If you don't answer within the wait time (60 seconds by default), Claude Code asks in the terminal as usual. Nothing is ever approved without your click.
- **Heads-up when it's done.** A notification when an agent finishes a long task (longer than 30 seconds by default) or is waiting for your input.
- **Today's activity** on the dashboard: sessions, prompts, tool calls, files edited, commands and approvals.
- **Changes to review.** When an agent finishes a turn that changed files, Pomo offers them as your next focus task (see [below](#review-your-agents-changes)).

### A mochi for every agent

Each coding agent gets its own little mochi on the timer, right next to Pomo, in its own color: Claude Code is Peach, Codex CLI is Snow and Gemini CLI is Blueberry, and when more sessions run at once they get Strawberry, Custard, Taro and more. The mochis are there from the start, even before you connect anything: an agent with no session running naps on the timer, and one you haven't connected yet is faded, so you can see who's there to connect. You can tell what every agent is doing at a glance:

- **Naps** while the agent is idle, or has gone quiet for 10 minutes: eyes closed, a slow breath and a drifting "z".
- **Sweats** while it works: a busy little bounce and a drop of sweat.
- **Puts a hand up** when it needs you, for a permission or a question, with a "!" over its head.
- **Waves** when it's done, then sits there happily until it dozes off.

<div align="center"><img src="docs/agent_mochis.png" alt="The island with four agents' mochis beside Pomo, compact and open, and the five moods: naps when idle, sweats while working, hand up when it needs you, waves when done, happy a while after" width="760"></div>

On the island the mochis sit between Pomo and the time, and the pill grows a little for each. With more than four agents, the ones that need you or are busy get the seats and the rest show as *+2*. On the orb they sit on the rim, beside Pomo. Each agent keeps its mochi while it runs, and the same mochi shows in the panel's Agents tab.

Hover a mochi to see which project it is and what it's doing; rest on it and the panel opens on your agents. Click it and it jumps, and your agents open in the panel (click a faded one and *Settings > Agents* opens, where you connect it). Turn the mochis off in *Settings > Agents* to get the small status dot back.

### Codex CLI and Gemini CLI

Connect them the same way, with **Connect Codex** and **Connect Gemini** in *Settings > Agents*:

- **Codex CLI:** Pomo adds its hooks to `%USERPROFILE%\.codex\hooks.json`. Codex asks you to trust new hooks once: run `/hooks` in Codex and trust Pomo's. You get live status, approvals in Pomo (Allow, Deny, Deny with a note), changes to review (Codex's patches are counted file by file), and replies when a turn ends.
- **Gemini CLI:** Pomo adds its hooks to `%USERPROFILE%\.gemini\settings.json` (needs a Gemini CLI with hooks). Gemini runs every hook in line, so Pomo only listens to what it needs: your prompts, file edits and commands, the end of a turn and its notifications. You get live status, changes to review, a heads-up when it waits for permission in the terminal, and replies when a turn ends.

Cards and notifications name the agent (*web: Codex finished*). As with Claude Code, your other settings are kept, a backup is saved the first time, and *Disconnect* removes only Pomo's entries. Multiple-choice questions are answered in Pomo for Claude Code only, since only Claude Code lets a hook answer them.

### Answer Claude from Pomo

When you're away from your terminal (Pomo checks whether a terminal or code editor is in front), Claude Code's messages come to Pomo, word for word:

- **Questions.** When Claude asks a multiple-choice question, the card shows the question and every option exactly as Claude wrote them. Click an answer, or type your own, and Claude carries on with it.
- **When a turn ends.** The card shows Claude's final message, and you can type a reply that Claude picks up as your next instruction. *Done* (or no reply within 45 seconds) lets Claude stop as usual.
- **Permission prompts.** Besides *Allow*, *Deny* and *In terminal*, *Deny with a note* tells Claude what to do instead.

At your terminal, nothing waits: Claude Code asks and stops there as usual, and Pomo only shows the news. Turn each part on or off in *Settings > Agents*.

<div align="center"><img src="docs/agent_reply.png" alt="Claude's question with two options, and Claude's message at the end of a turn with a reply box" width="760"></div>

### Review your agents' changes

Agents write code; somebody has to read it. When an agent finishes a turn that changed files, Pomo turns that into focus work for you:

- **The finish notice offers it.** *api: Claude finished. It changed 4 files (+138 / -26 lines): limits.py, app.py, test_limits.py and README.md. Review them in your next focus session?* **Review next** makes *Review Claude's changes in api* your next focus task (straight after the session you're in, or first in your plan).
- **It waits for you.** Reviews you leave for later wait in *Reviews waiting* on the panel's Agents tab, on the dashboard, and on the "Where was I?" card when your break ends. More changes in the same project add up to one review.
- **Done when you've focused on it.** Finish a focus session on a review and it leaves the list (and counts toward the *Code reviewer* quest).

During quiet focus the offer waits for your break card. Turn it off in *Settings > Agents*. Line counts are estimated from the edits the agent made.

<div align="center"><img src="docs/review.png" alt="api: Claude finished. Done after 06:41. It changed 4 files (+138 / -26 lines). Review them in your next focus session? Review next, Later" width="328"></div>

### Agent-paced pomodoros

Pomo fits your focus sessions around your agents:

- **Break while it works.** When Claude has been on a long task (2 minutes by default) and you're well into a focus session, Pomo offers your break now. *Break now* counts the session as done, and Pomo tells you when Claude finishes.
- **Focus while you wait.** When Claude starts a long task and your timer is idle, Pomo suggests a focus session of your own.
- **News on your break.** During focus, finished and waiting notices are held and shown together on your break card. Permission requests still come through right away.
- **Back to focus.** When Claude finishes during your break, the notice offers to start your next focus session.
- **On the dashboard:** how long your agents worked today, and how much of it overlapped with your focus and your breaks.

<div align="center"><img src="docs/pacing.png" alt="web is on a long task: Claude has been working for 4 minutes. Good moment for your break?" width="328"></div>

Watching never slows Claude Code or Codex down: everything except answering runs in the background. (Gemini CLI runs every hook in line, so Pomo listens to only a few of its events, each a quick hand-off.) If Pomo isn't running, your agent behaves exactly as before. Agent events stay on your PC: they travel over a local named pipe that only your Windows account can open.

To stop, click **Disconnect** for that agent in the same place. Only Pomo's own entries are removed.

## Ask Pomo

Click the chat button on the timer to chat with Pomo, powered by the AI of your choice. Pomo knows your timer, your focus stats, your current task and what your agents did today, so you can ask things like:

- *Plan my task*: splits your current task into pomodoro-sized steps.
- *My week*: observations about your week, and one suggestion.
- *My day*: a short review of today.
- *Agents today*: a per-project summary of your coding agents' work.
- *Pep talk*: a nudge before your next session.

<div align="center"><img src="docs/chat.png" alt="Ask Pomo: the bring-your-own-key panel, and a chat planning a task into pomodoros" width="760"></div>

**Ask Pomo can do it for you.** Say what you want and Pomo sets it up. It can start a focus session or a break, set your current task, line up a plan of tasks (each with a number of pomodoros), and change your session lengths. A line in the chat shows what it did. Your plan is on the panel's Timer tab, and when a focus session ends the card tells you what's next.

<div align="center"><img src="docs/ask_tools.png" alt="Ask Pomo setting up three 45-minute rounds on chapter 3 and starting the first one" width="350"></div>

**Review my day.** The *My day* chip asks for a short review of your day: what you got done, how your sessions felt, what your agents did, and one thing to carry into tomorrow. From 6 PM (change it in *Settings > AI*), Pomo offers this review once a day. It only asks the AI if you say yes.

**Pick your AI, bring your own key.** There is no subscription: you pay the provider directly for what you use.

| Provider | Models to start with | Key from |
|---|---|---|
| Anthropic (Claude), the default | Claude Opus 5.5, Sonnet 5.5, Haiku 5.5, Fable 5.1, Opus 5 | [console.anthropic.com](https://console.anthropic.com/settings/keys) |
| OpenAI (ChatGPT) | GPT-5.4, GPT-5.4 mini, GPT-5.4 nano | [platform.openai.com](https://platform.openai.com/api-keys) |
| Google Gemini | Gemini 3.5 Flash, Gemini 3.1 Pro (preview), Gemini Flash (latest) | [aistudio.google.com](https://aistudio.google.com/apikey) |
| xAI (Grok) | Grok 4.6, Grok 4.3 | [console.x.ai](https://console.x.ai) |
| OpenRouter | Auto, plus hundreds of models from every lab behind one key | [openrouter.ai](https://openrouter.ai/keys) |

1. The first time you open Ask Pomo, it asks for a key. Click **Get a key**, create one, and paste it in.
2. Pomo checks the key with a free call that uses no tokens. Then you're ready to chat.
3. Click the model name under *Ask Pomo* to switch provider or model at any time.

New models come out all the time, so in *Settings > AI* you can also click **Load models** to see every model your key can use, or type any model ID. Each provider's key is stored encrypted for your Windows account and is only ever sent to that provider. If no key is saved, Pomo uses `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `XAI_API_KEY` or `OPENROUTER_API_KEY` from your environment.

<div align="center"><img src="docs/providers.png" alt="The key panel for OpenAI, and the menu to switch provider and model" width="760"></div>

**Privacy:** nothing is sent until you ask something (the one exception is the learning loop's curious question, see [Learn it for real](#learn-it-for-real)). Then Pomo sends, to the provider you picked, your question plus a short summary: timer state, focus stats, task names, your plan, parked thoughts, how your sessions felt, your focus score, your habit rank and today's habits (their names, and which are done), and agent activity (project names, prompts and tool counts).

### Talk to Pomo

Ask out loud instead of typing:

- **From any app:** hold **Ctrl+Alt+Shift+Space**, say your question, and let go. A little card shows Pomo listening; then Ask Pomo opens with your question and answers it.
- **In Ask Pomo:** hold the mic button while you speak, or click it once and just talk: Pomo stops when you pause (or when you click again).
- **Replies read aloud:** click the speaker in Ask Pomo's header (or turn on *Read Pomo's replies aloud* in *Settings > AI*) and Pomo reads its answers in its own cute voice, its mouth moving along. It stops when you ask something new.

Who turns your voice into text is up to you (*Settings > AI*, *Talk to Pomo: hear me with*):

| Choice | How | Your voice goes to |
|---|---|---|
| This PC | Windows' own speech recognition, offline | Nowhere: it stays on your PC |
| OpenAI | OpenAI's transcription, with your OpenAI key (the most accurate) | OpenAI |
| Gemini | A Gemini model, with your Gemini key | Google |
| Automatic (the default) | OpenAI or Gemini when Ask Pomo already uses that provider, this PC otherwise | As above |

Replies are read by a Windows voice on your PC (pick one in *Settings > AI*), made into Pomo's own cute voice: a higher, sing-song pitch that changes a little from sentence to sentence, then lifted and softened so it sounds small and warm instead of robotic. It's all done on your PC with nothing sent anywhere, and long replies start right away because Pomo reads them a few sentences at a time. Untick *Pomo's own cute voice* for the plain Windows voice. Pomo uses Windows' speech engines through Windows PowerShell, so there's nothing extra to install. Windows asks whether desktop apps may use your microphone (*Settings > Privacy & security > Microphone*); Pomo only listens while you hold the shortcut or the mic.

<div align="center"><img src="docs/talk.png" alt="The Listening card with Pomo in headphones and a level meter, and Ask Pomo reading its plan aloud with the speaker on" width="760"></div>

## Using the timer

| Action | How |
|---|---|
| Start / pause | Hover, then click the round play button, or press **Space** |
| Reset / skip | The buttons next to play, or **R** / **S** |
| Edit the time | Double-click the time and type a value. When the timer is idle, whole minutes become the new default for that mode. While it is running, this changes the time left. |
| Nudge the time | Scroll over the timer: 1 min per notch (Shift or Ctrl: 5 min), or **Up** / **Down** |
| Dashboard, Ask Pomo, timer style, settings | The small buttons along the top of the timer (hover to see them) |
| Notes | **Open notes** on the panel's Notes card (Home and Notes tabs), with a quick note box for today's note; with the panel off, the **Notes** button on the open island and the box beside it (Enter adds the line); the notebook button on the orb |
| Sticky notes | The sticky-note button beside Pomo on the island, or on the orb's rim |
| Move it | Drag the orb anywhere. Drag the island along any edge of the screen, or round a corner to another edge |
| Play | Poke, pet or double-click Pomo; click the dango to feed a treat or the petal for the games |
| Music | The now-playing row on the island, or the music badge on the orb: previous, play/pause, next |
| Focus sounds | The headphones button beside Pomo on the island, or on the orb's rim |
| From any app | The [global shortcuts](#global-shortcuts): start or pause, skip, park a thought, music, show or hide, talk to Pomo |
| Taskbar | Hover Pomo's taskbar button for reset, play/pause and skip; click it to bring the timer up |
| Ultra focus | The lightning button beside Pomo on the island, or on the orb's rim (it glows gold while it's on) |
| Everything else | Right-click the timer: the panel opens on its Pomo tab, with talking to Pomo, study, games, breathing, Pomo's room, quests, themes, outfits, the timer style, your daily goal, updates, run on startup, hide and quit. Right-click again to tuck it away. The tray icon's menu keeps the basics: start or pause, skip, Pomo's menu, dashboard, settings, show or hide, quit |
| Tray icon | Click to bring the timer back; double-click for the dashboard |

## Dashboard

Open it with the chart button on the timer, from the top of the panel or by double-clicking the tray icon.

<img src="docs/dashboard.png" alt="The Pomo dashboard" width="100%">

- **Today:** focus time, and pomodoros against your goal.
- **KPIs:** focus time and pomodoros (with change vs the previous period), average per active day, completion rate, current and best streak, peak hour, best day, and break time.
- **Charts:** daily focus with a goal line, a consistency heatmap, top tasks, time of day and weekday rhythm.
- **Focus garden:** your sakura tree and the next outfit to earn.
- **Insights:** your best focus length, how your sessions felt, your focus score, and where your focus time went.
- **My path and Study log:** your goal and today's step, with a button to start it, your log's streak, your level and XP, review cards due, the focus ladder's next rung and urges ridden out today, with buttons for the review cards and the skill tree.
- **Quests and badges:** today's three quests with their progress, and every badge you've earned.
- **Pomo's room:** the room you're furnishing, what's next to earn, and every item so far.
- **Coding agents:** today's sessions, prompts, tool calls, files edited, commands and approvals, how long agents worked and how much of it overlapped with your focus and breaks, what is running right now, and the changes waiting for your review.
- **Session log:** a table of every session, with CSV export.
- **Range filter:** 7 days, 30 days, 90 days or all time.

## Settings

| Tab | What you can change |
|---|---|
| Timer | Focus, short and long break lengths; long break interval; daily goal (the timer always flows on until you pause it) |
| Focus | Session ratings and length tips, Pomo cheering you on, away detection, the distraction check-in and its list, quiet focus, the break card, "Where was I?" when a break ends, naming sessions after your project (ask, automatically or off), daily quests, the morning card, the starter session's length, the evening study log, app lock and its apps, the learning loop, Study with Pomo, the focus wallpaper, its scene and how often it changes, the focus ladder |
| Alerts | Notifications, pop-up card, sound, volume, repeats, idle reminder |
| Appearance | Theme, timer style (island or orb), show Pomo, Pomo's outfit, Pomo dressing for what you're doing, tuck the island away when idle, orb size, opacity, fade while focusing, always on top, show task, colors for each mode |
| Agents | Connect or disconnect Claude Code, Codex CLI and Gemini CLI, a mochi for every agent, suggesting reviews of agent changes, answer permission requests in Pomo, how long to wait for your answer, finish notifications, answering Claude's questions, replying when a turn ends (and how long the agent waits), break suggestions for long agent tasks |
| AI | Provider and model for Ask Pomo, your key for each provider (save, check, remove), load your models, when to offer the day review, who hears you when you talk to Pomo, reading replies aloud, the voice and Pomo's own cute voice |
| Shortcuts | Global shortcuts on or off, and each key combination (including the talk shortcut) |
| General | Run Pomo on startup, updates (on or off, bug fixes on their own, check now, update now), Pomo on the taskbar, the panel, remembering what you copy, switching to gaming mode, focus sounds (which one, volume, only while focusing), music controls, Pomo listening along, music following the timer, move the orb back to its corner, open the data folder, export CSV, clear history |

Your data lives in `%APPDATA%\Pomo`: `settings.json` (with your quests, badges, your path, its big picture, your XP, reviews waiting and your typing races), `history.db` (pomodoros with their ratings, agent activity, parked thoughts, your study log, review cards, urges ridden out and, if the check-in is on, minutes per app), `cache\` (the focus sounds once they're made), `updates\` (a downloaded update until it's installed), `wallpaper.json` (only while the focus wallpaper is up: the wallpaper to put back), `stickies.json` (your sticky notes and where they sit), `crash.log` (a line each time Pomo starts and, if it ever crashes, where every part of it was at that moment, plus any error Pomo got past: send it along with a bug report; it holds no notes, tasks or keys), `starting` (there only for Pomo's first 20 seconds: if a start doesn't get that far, the next one knows and looks for a fix), the Shelf's files, the Launcher's apps and your weather city (in `settings.json`) and, if you saved one, `ai_key.bin` (your API key, encrypted). Your notes are Markdown files in your notes folder (*Documents\Pomo Notes* unless you chose another), which stays put if you uninstall Pomo. Window titles (for "Where was I?" and project names) and the Clipboard tab's history are never written to disk. Gaming mode's readings stay on your PC. When you talk to Pomo, the recording and the replies it reads aloud only pass through a temporary file in `cache\`, deleted as soon as Windows is done with it. To check for updates, Pomo asks GitHub's public API for the latest release every hour (and once more if it ever fails to start); nothing about you is sent with it. The Microsoft Store version doesn't: the Store updates it, and Windows keeps its data in Pomo's own app data, removed when you uninstall it. The full privacy policy is in [PRIVACY.md](PRIVACY.md).

## For developers

### Run from source

From the project folder, in PowerShell or Command Prompt:

```powershell
.\run.bat
```

The first run creates a `.venv` and installs the dependencies (PySide6 and the Anthropic SDK). To try the dashboard with sample history (kept in a separate data folder), run `.\run.bat --demo`.

Run the tests with `python tools\run_tests.py`, which runs each test module in a Python of its own (as the build does), or all in one go with `python -m unittest discover -s tests -t .`.

Pomo doesn't see your music? Run `python main.py --media-check` (or `Pomo.exe --media-check | more` in an installed copy). It prints the media sessions Windows reports and the song Pomo would show.

### Build the installer locally

Install [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`), then run:

```powershell
.\build.bat
```

This runs the tests, then writes two files:

- `dist\Pomo-Setup.exe`, the installer
- `dist\Pomo-portable.zip`, the portable build

### Sign the build

Windows Smart App Control blocks an app it doesn't recognise unless every binary it loads is signed with a certificate from a CA in Microsoft's Trusted Root Program, and each release is new files Microsoft hasn't seen yet. When a certificate is set up, `build.bat` signs every `.exe`, `.dll` and `.pyd` in `dist\Pomo` that isn't signed yet (Pomo.exe and a few Python extensions: Qt, Python and Microsoft sign their own), then Inno Setup signs the uninstaller and `Pomo-Setup.exe`. Set one of:

- `POMO_SIGN_CERT_SHA1`: the thumbprint of a code signing certificate in your Windows certificate store (a USB token, Certum SimplySign and the like), used with `signtool` from the Windows SDK.
- `POMO_SIGN_COMMAND`: any command that signs one file in place, with `{file}` where its path goes, for signing services such as Azure Artifact Signing.

Without either, the build is unsigned and says so; set `POMO_SIGN_REQUIRED=1` to make that an error. `python tools\sign.py --list dist\Pomo` shows what still lacks a trusted signature. The details are in [`tools/sign.py`](tools/sign.py).

### The Microsoft Store package

The Store version is the same build in an MSIX package, which the Store signs, so Smart App Control trusts it. After `build.bat`, run:

```powershell
python tools\make_msix.py
```

This writes the package layout to `dist\msix\` and, if the Windows SDK's `makeappx.exe` is installed, `dist\Pomo.msix` to upload to Partner Center. The package identity comes from Partner Center's *Product identity* page: set `POMO_STORE_NAME`, `POMO_STORE_PUBLISHER` and `POMO_STORE_PUBLISHER_NAME` (and `POMO_STORE_DISPLAY_NAME` if the name you reserved isn't Pomo), or the same names as repository variables for GitHub Actions, which builds `Pomo.msix` on every push. Without them you get a package for testing on your own PC: with Developer Mode on, `Add-AppxPackage -Register dist\msix\AppxManifest.xml` installs it straight from the layout.

Packaged, Pomo leaves updates to the Store, starts with Windows through the package's startup task (you can also turn it off in Task Manager's *Startup apps*), and points agent hooks at its `pomo.exe` alias, since each Store update installs to a new folder. The manifest is [`installer/AppxManifest.xml`](installer/AppxManifest.xml), and the Store listing links to [PRIVACY.md](PRIVACY.md).

### Publish a release

The workflow in [`.github/workflows/release.yml`](.github/workflows/release.yml) builds the installer on every push. When you push a version tag, it also publishes a GitHub Release:

1. Bump `APP_VERSION` in [`pomodoro/__init__.py`](pomodoro/__init__.py) and commit.
2. Tag and push the tag:
   ```bash
   git tag v1.2.0
   git push origin v1.2.0
   ```
3. GitHub Actions builds `Pomo-Setup.exe` and `Pomo-portable.zip` and attaches them to the release, with `Pomo-Setup.exe.sha256`. Installed copies of Pomo find the release within an hour, verify the installer against that checksum and offer the one-click update.

The download button at the top of this README always points to the latest release, so it needs no edits.

### Project layout

```
main.py                     entry point, single-instance guard, hook mode, FocusOrb data migration
pomodoro/engine.py          timer state machine (monotonic clock, cycles, logging)
pomodoro/island.py          the island on the screen's edge (the default timer style): the pill, the column, dragging it
pomodoro/edges.py           where the island sits: edges, spots along them, its outline (plain geometry)
pomodoro/orb.py             the floating round timer
pomodoro/pomo.py            Pomo: drawing, moods, outfits and animation (all in code, no image files)
pomodoro/agent_mochi.py     a little mochi for every coding agent: its flavor, mood and drawing
pomodoro/game.py            the games window and Petal Catch
pomodoro/stack.py           Mochi Stack
pomodoro/memory.py          Memory Match
pomodoro/typerace.py        Typing Race
pomodoro/toast.py           pop-up cards (session alerts, welcome, agent approvals)
pomodoro/agents.py          live coding-agent sessions and approvals, over a local named pipe
pomodoro/hook.py            the hook client the agents run, translating Codex and Gemini into Claude Code's terms
pomodoro/claude_hooks.py    connects / disconnects Pomo in Claude Code's settings.json
pomodoro/agent_hooks.py     connects / disconnects Pomo in Codex CLI's hooks.json and Gemini CLI's settings.json
pomodoro/reviews.py         the agent review queue: changed files turned into focus tasks
pomodoro/workspace.py       the window you worked in, and the project and git branch open in your editor
pomodoro/quests.py          daily quests, badges and their drawings
pomodoro/cheer.py           a few warm words from Pomo during focus, in a bubble that fades
pomodoro/soundscapes.py     focus sounds: the recordings made into seamless loops, and brown noise and lo-fi synthesized
pomodoro/sounds/            the rain and café recordings (MP3)
pomodoro/audio.py           sound in and out through Windows' waveOut and waveIn (focus sounds, the mic), MP3 decoding
pomodoro/voice.py           Talk to Pomo: push-to-talk, speech to text, replies read aloud
pomodoro/taskbar.py         the taskbar button: progress, thumbnail buttons and the live preview
pomodoro/updater.py         updates from GitHub Releases: check, download, verify, one-click silent install
pomodoro/releases.py        Pomo's releases on GitHub (versions, the latest, its installer), with no Qt: the rescue uses it
pomodoro/rescue.py          when Pomo can't start: get the fixed version and install it, or say there's none yet
pomodoro/ai.py              Ask Pomo: context, streaming replies and key checks (Anthropic SDK, OpenAI-compatible APIs)
pomodoro/providers.py       the AI providers and their models
pomodoro/agent_card.py      Claude Code's questions, permission prompts and end-of-turn messages, answered in Pomo
pomodoro/chat.py            the Ask Pomo window, with the bring-your-own-key panel
pomodoro/keystore.py        API key storage, encrypted with Windows DPAPI
pomodoro/media.py           now playing: reads and controls Windows' media sessions (WinRT), on a background thread
pomodoro/pacing.py          agent-paced pomodoros: break and focus suggestions, news held during focus
pomodoro/presence.py        away detection and the distraction check-in
pomodoro/insights.py        best focus length, focus score, agent overlap, songs left
pomodoro/planner.py         the task plan and Ask Pomo's tools
pomodoro/thoughts.py        the thought parking lot
pomodoro/breathe.py         Breathe with Pomo
pomodoro/garden.py          the focus garden and outfit unlocks
pomodoro/studypath.py       your path: goal, milestones, steps, today's step and the review (plain data)
pomodoro/path_window.py     the My path window
pomodoro/studylog.py        the study log in English, and its gentle English tutor
pomodoro/learnloop.py       the learning loop and focus ladder: review-card timing, prompts, the ladder's rules
pomodoro/learn_windows.py   Curious first, Teach Pomo, review cards and Ride the urge
pomodoro/skills.py          XP and levels, and the big picture's prompt and map
pomodoro/skill_windows.py   the skill tree and big picture window
pomodoro/wallpaper.py       the focus wallpaper: the picture, and swapping yours back safely
pomodoro/habits.py          the habit tracker: daily matches, the rank ladder, the month, Excel import
pomodoro/medals.py          the rank medals, and the rank's arc and bar
pomodoro/habit_window.py    the habit tracker window and the habit editor
pomodoro/notes.py           notes on disk: links, tags, backlinks, search, renaming, the daily note
pomodoro/notes_window.py    the notes window: the Markdown editor, the side panels and the graph
pomodoro/mermaid.py         Mermaid diagrams: reading the code, laying it out and drawing it
pomodoro/diagram_window.py  the diagram builder: the code on the left, the diagram on the right
pomodoro/mindmap.py         mind maps: the tree, Markdown and Mermaid in and out, layout and drawing
pomodoro/mindmap_window.py  the mind map builder: editing in place, dragging, saving
pomodoro/stickies.py        sticky notes: each little window, and saving them
pomodoro/panel.py           the panel: its window, tabs, quick actions and the cards pages are built from
pomodoro/panel_home.py      the Home tab, and the list of tabs
pomodoro/panel_pages.py     the Timer, Notes, Music, Agents and Habits tabs
pomodoro/panel_pomo.py      the Pomo tab: everything from the old right-click menu, as buttons
pomodoro/panel_calendar.py  the clock and weather card, and the Calendar tab
pomodoro/panel_desk.py      the Clipboard, Shelf, Launcher and Docs tabs
pomodoro/panel_system.py    the System tab and Home's quick controls
pomodoro/panel_gaming.py    the Gaming tab
pomodoro/system.py          volume, speakers, mic, brightness, Bluetooth, lock and screenshot (Core Audio, WMI, WinRT)
pomodoro/weather.py         the weather, from Open-Meteo
pomodoro/gaming.py          gaming mode: when it's on, and how the timer shows the readings
pomodoro/gamedetect.py      what's in front, and whether it's a game
pomodoro/telemetry.py       CPU, GPU, memory, temperatures and FPS (PDH, D3DKMT, RivaTuner, HWiNFO, PresentMon)
pomodoro/applock.py         app lock: locked apps put away during focus (and during Ultra focus), and the lock card
pomodoro/ultra.py           Ultra focus drawings: the aura, the spiky golden hair, fire in the eyes, the transformation
pomodoro/ultra_mode.py      Ultra focus windows: picking apps to block, the transformation on screen, powering down
pomodoro/room.py            Pomo's room: the items, what earns them, where they go and how they're drawn
pomodoro/hotkeys.py         global shortcuts (Win32 RegisterHotKey)
pomodoro/music_card.py      the mini player card, and cover drawing shared with the island
pomodoro/dashboard.py       dashboard window
pomodoro/charts.py          hand-painted charts (no matplotlib, keeps the build small)
pomodoro/settings_dialog.py settings window
pomodoro/app.py             controller: tray, menus, notifications, wiring
pomodoro/config.py          settings, outfits and the FocusOrb to Pomo data move
pomodoro/storage.py         SQLite history (pomodoros and agent events)
pomodoro/stats.py           KPI calculations
pomodoro/sounds.py          alert sounds synthesized at runtime
pomodoro/theme.py           the twelve pastel themes, stylesheet
pomodoro/icons.py           button glyphs and the Pomo app icon
pomodoro/winutil.py         Windows helpers: run on startup, dark title bars, bringing a window back to the front
pomodoro/ui_gc.py           Python's cycle collector, run on the UI thread only, so no worker thread frees a Qt object
pomodoro/crashlog.py        crash.log: every thread's stack if Pomo crashes, Qt's warnings about threads, uncaught errors
installer/Pomo.iss          Inno Setup installer script (also removes FocusOrb when upgrading, and runs silent updates)
tools/prepare_build.py      generates the .exe icon, installer artwork and version info
tools/sign.py               code-signs the build, the installer and the uninstaller for Smart App Control
tools/make_msix.py          builds the Microsoft Store package from the build and installer/AppxManifest.xml
tools/fetch_presentmon.py   downloads Intel's PresentMon for gaming mode's FPS, checking its hash
PRIVACY.md                  the privacy policy (linked from the Store listing)
tests/                      unit tests
```
