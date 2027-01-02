# Voidrec guide

Everything Voidrec does, in detail. For a quick start, see the [README](../README.md).

- [Recording](#recording)
- [The tray icon and the window](#the-tray-icon-and-the-window)
- [The viewer](#the-viewer)
- [Clips](#clips)
- [Storage and clean-up](#storage-and-clean-up)
- [Files Voidrec keeps](#files-voidrec-keeps)
- [Updating](#updating)
- [The portable voidrec.exe](#the-portable-voidrecexe)
- [Problems](#problems)
- [Limits](#limits)

## Recording

Voidrec records every game (every mode) by itself. It starts as soon as the game starts, on the loading screen, so the video
covers the whole game from second 0. After the nexus falls it keeps recording while the end screen is up, and stops about a
second after you click *Continue*, so your desktop and the client are not recorded. If the end screen stays open for
3 minutes, it stops anyway. Replays you watch in the League client are not recorded.

When a game is saved it opens in Voidrec by itself, ready to watch, and you get a notification. Click it, right away or later in
Windows' notification panel (the speech bubble at the end of the taskbar), and Voidrec comes up on that game. This also
works after you have quit Voidrec: Windows starts it again. Windows keeps a notification in the panel for up to three days.

**What is in the video:** only the League window, not the rest of your screen. Windows on top of it are not in the video.
It is recorded at the size you play at (a 1440p game in 1440p), 50 frames per second, by your graphics card (NVIDIA, AMD or
Intel; if none can, the processor does it, at 30 frames per second). A minimised game window cannot be filmed.

**What is in the sound:** only the game's own sound. Your music, Discord and voice chat are not recorded, and it doesn't matter
which speakers or headset you use.

**Smoothness and picture quality:** choose them in **Settings > Recording**. Smoothness is 30 or 50 fps (50 unless you change
it); picture quality is *Smaller files*, *Normal* or *Sharp*. Below them is about how much an hour of playing takes. A change
counts from the next game: one that is being recorded goes on as it began. If your screen runs at 60 Hz, 50 fps has more
pictures but not perfectly even steps (50 does not divide into 60), and 30 fps is even: try both and keep what you like.

**Size:** roughly, for an hour of playing with an NVIDIA card:

| | 1080p | 1440p |
| --- | --- | --- |
| 50 fps, Normal | about 1.7 GB | about 2.9 GB |
| 50 fps, Smaller files | about 0.5 GB | about 0.8 GB |
| 50 fps, Sharp | about 5.5 GB | about 9.3 GB |
| 30 fps, Normal | about 1.2 GB | about 2.1 GB |

These are calculated from measurements with an RTX 3070 in ARAM Mayhem games. A quiet game is about 10% smaller, a busy one up
to 15% bigger. AMD and Intel cards work differently and have not been measured: for those, Settings shows
sizes calculated from what the card is asked for. Other game modes have not been measured either.

**What it costs the game:** Windows itself takes a little as soon as anything films a window. With a frame-rate limit set in
League and some headroom on the graphics card, no frames are lost. With the card at 100%, expect 1-7% fewer frames
(measured on an RTX 3070 with a 144 Hz screen).

## The tray icon and the window

Voidrec runs in the background from the moment you sign in to Windows. While it waits for a game it uses next to no processor.

**The tray icon** is in the taskbar corner: a little gold creature with one eye. On Windows 10, new icons start hidden behind the
**^** arrow; drag it onto the taskbar to always see it. Its eye opens **wide and red while a game is being recorded**.
Point at it to see what Voidrec is doing.

- **Click** it to open Voidrec's window, or bring it to the front.
- **Right-click** it for the menu: *Open Voidrec*, what it is doing, *Start with Windows*, *Open log*, *Save logs for support*,
  the version and *Quit Voidrec*, plus *Update to v...* when there is a newer one. Quitting during a game asks first, and saves the game as far as it got.

**When the games drive is getting full** (under 20 GB free), a notification says so, with about how many hours of games still
fit. A second one comes when the next game may not fit: with less free than twice your biggest recent game (while a game is
recorded, it is on the drive twice), or under 3 GB. Voidrec goes by the size of your last five games. This only happens between
games, never during one.

**When the games drive is missing** (unplugged, or a network drive that isn't there), games can't be recorded. A notification
says so when you open League, while there is still time to connect the drive. If you start a game anyway, a second one says that
this game is not being recorded. Connect the drive and Voidrec goes on by itself, with a third notification: a game that is on is
recorded from then on. Or click the notification and choose another folder (see [Storage](#storage-and-clean-up)). If the drive is
unplugged during a game, you are told right away, and what happened in the game is still saved. Windows may hold notifications
back while a game is full screen.

**Voidrec's window** is Microsoft Edge (or Chrome) showing Voidrec as an app, with no tabs or address bar. It doesn't touch your
normal browser, its tabs or its sign-ins. The same page also opens at http://127.0.0.1:8765 in any browser on this PC.
Closing the window doesn't stop Voidrec. Starting Voidrec again (`Start Voidrec.bat` or `voidrec.exe`) just opens the window:
only one Voidrec ever runs.

The bottom-left corner of the window shows what the recorder is doing ("Recorder on · waiting for a game", or a red dot and
"Recording Kai'Sa · ARAM Mayhem"). If a recording went wrong, it says so there in orange, and a notification tells you right away.
An orange dot and "Not recording" mean that the next game can't be recorded: the games drive is missing, or Windows doesn't let
Voidrec write to the games folder.

## The viewer

**History** (left) lists your games by day, newest first. Each day says how many you won and lost. A day is the date a game
started on, so one that began after midnight belongs to the new day. Each game shows your champion, Win/Lose, how many clips
you made from it (if any), your best multikill and your K/D/A, then the time it started, its length, the mode and the file size. If you click *Continue* before the game has said who won, Voidrec gets that from the League client
a few seconds later, and the "Game saved" notification waits for it (leave the client open). If Voidrec could not ask then, it
does so once when it next starts and the client is open. A game your match history does not list, such as Practice Tool,
shows "?". The **Clips** tab lists your clips. The bottom-left shows how much space your games use.

**Search** (the box above the list, or `Ctrl` + `F`) shows only the games that fit what you type, and how many of them you won and
lost. You can type:
- your champion: `kaisa`, `cho gath`, `heimer`, or initials such as `mf` (a small typing mistake is fine)
- `win` or `lose`
- your best multikill: `penta`, `quadra`, `triple`, `double`
- the mode: `mayhem`
- a day: `today`, `yesterday`, `monday`, `december`, `2026-12-29` or `12-29`

With several words, a game must fit all of them: `shaco win` shows the Shaco games you won. On the **Clips** tab the box looks
through the clips' names, champions and days. To see everything again, click the x in the box or press Esc. If a new game is saved
that your search would hide, the search is cleared, so you always see it.

**Events** lists what happened, beside the video: your kills, deaths, assists and multikills. Each row reads the same way: who
did it, an arrow, then who it was done to ("You killed Ahri", "Zed killed you", "Kai'Sa: Triple Kill"). A multikill is one event
with everybody it killed, at the time of its first kill; what else happened during it comes after it. The event the video
has reached is highlighted and the list follows the video. If you scroll it by hand, a *Follow video* button brings it back;
it also comes back by itself after a few seconds. Click an event to watch it, starting 3 seconds before.

**Show** switches the event types on and off. The numbers are your K/D/A: *Kills* counts every kill, also those in a multikill.
*Others' events* adds everyone else's kills and multikills. Multikills are counted the way League counts them (Voidrec uses the
game's own report).

**Timeline**
- Click or drag anywhere on it to move through the game. A dashed line follows the mouse and shows the exact time you will land on.
- The mouse wheel zooms around the pointer; Shift + wheel pans. The strip underneath shows the whole game and the part you are
  zoomed in on (drag it to pan). Zoomed in far enough, you can put the playhead on a single frame.
- Click a marker to watch it, starting 3 seconds before. A thin mark is a single event; a bar with a number is a multikill, from its
  first kill to its last.
- The small gold marks at the top are the clips you made from this game, each from where it starts to where it ends. Point at one to
  see its picture and name, and click it to play the clip. Clips of the same moment have their marks side by side; zoom in to
  pull apart those that are close together. While you make a clip, the marks are dim.

**Player:** click the video or press Space to play and pause. Under the video are Play, Mute and the volume (point at the slider
and use the mouse wheel for 5% steps). The volume only affects the viewer, never your clips.

**Only the action** (the button beside the volume, or `A`) plays one of your kills or deaths after the other and skips what lies
between. The time on the button is how long that takes at normal speed. Each part starts about 8 seconds before a kill or death and ends 5 seconds after
it; parts with less than 5 seconds between them are played as one. While it is on, these parts are gold on the timeline and so is
the playhead; point at the button to see them before you switch it on. It plays the kills and deaths that **Show** shows: switch
*Deaths* off there for only your kills. Switched on while the video is paused, it waits for **Play**. After the last part it stops, and Play starts at the first one again.
You can still go anywhere: click in a part of the timeline that is not gold, or use the keys, and the video plays on from there; the
skipping goes on after the next gold part. It stays on for the next game you open, until you switch it off or close the window.

**Speed:** the short slider at the right plays the video slower or faster, from 0.25x (a quarter of the speed) to 2x, with its sound. Drag it, click on
it, or point at it and use the mouse wheel for small steps; the keys `<` and `>` go through 0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75 and 2.
Normal speed, 1x, is in the middle, and the slider stops there by itself. To get back there quickly, double-click the slider or click the number beside it, which is
gold at any other speed. The speed stays for the next game you open and is the same for a clip you watch; it is 1x again when you open
Voidrec's window anew. Your clips are always made at normal speed.

**Full screen:** the button left of the keyboard one, `F`, or a double click on the video; the same again, or Esc, brings you
back. Move the mouse, and a bar shows at the bottom: the whole game with its events, and under it the controls and the time.
Click or drag on it to move through the game, point at an event to see what it is, click it to watch it. The gold marks above it are
your clips from this game, as on the timeline: a click opens one over the full screen, and you are back there when you close it
(Esc closes it and ends the full screen as well). The bar hides after a moment while the video plays; the keys that jump show it briefly. All keys work there. If you set a clip with `C`, `I` or `O`,
the bar shows its range in gold; *Finish the clip* in the message takes you back to the window, where you give it a name and
save it.

**Keys**

| Key | Does |
| --- | --- |
| Space | Play / pause |
| `A` | Only the action, on / off |
| `N` / `P` | Next / previous event |
| `,` / `.` | One frame back / forward |
| `<` / `>` | Slower / faster |
| ← / → | 5 seconds back / forward |
| `I` / `O` | Set clip start / end |
| `C` | Clip the highlighted event |
| `M` | Mute |
| `F` | Full screen (or double-click the video) |
| `Ctrl` + `F` | Search your games and clips |
| `?` | Show all keys |

The keys that play and move work in a clip you have opened, too; there, `N` and `P` go to the next and previous clip.
They also work while your keyboard is set to Greek or another alphabet: press the key with that letter on it.

**Layout:** drag the bar beside the History list, or the handle between the video and Events, to change their widths
(double-click resets them; Voidrec remembers them). In a tall, narrow window (for example on a screen turned upright), Events
moves under the timeline by itself, so the video can use the whole width. The clip panel then takes its room from the Events
list: it shows fewer events until you close the panel, or none in a very small window.

In a narrow window, only the number is there for the speed: click it, and the slider shows above it. *Only the action* is then a button
with just its symbol (two arrows), and in a very narrow window so is Play. In the narrowest the speed is not there; the keys `<` and `>`
still change it, and the number then shows in place of the volume until the speed is 1x again.

In a window too small for everything, the left column steps aside: the button with the three lines at the top left shows History,
Clips and Settings again (so does `Ctrl` + `F`). In a very small one there is no room for the Events list either; the timeline and the keys still take you
to every event. With more room, both are back as they were.

**Settings > Viewer** sets how far before an event playback starts (default 3000 ms), and how much a clip includes before and
after an event (default 4000 ms each).

The champion pictures come from Riot's Data Dragon; turret, minion and monster pictures come from Community Dragon (a fan-run
copy of the game's files). Voidrec downloads each once and keeps it. Offline, a champion shows its initials instead.

## Clips

1. Press **Clip** on an event (it shows on the highlighted row and when you point at a row), or press `I` and `O` while watching.
2. Drag the gold edges on the timeline, or type exact times. Preview it if you like.
3. Pick a quality, type a name if you like, and press **Create clip** (or Enter in the Name field).
   - *Balanced*: about the size of that stretch of the recording, often less.
   - *Best*: at most about a quarter bigger. A clip can't look better than the recording.
   - *Fit under N MB*: a limit, for example for Discord. You get the *Best* clip if it is small enough, otherwise it is squeezed to fit.

A clip's name is also its file's name, so it can be anything Windows allows in one, in any language. The characters Windows
doesn't allow (`\ / : * ? " < > |`) are not taken when you type or paste them, and a short message at the field says so. Without a name, a
clip is called after your champion and the time.

Clips start and end on exactly the frames you chose. You can make one while you play: the game gets the processor first, the
clip whatever it leaves. Clips appear in the **Clips** tab, and as gold marks on the timeline of the game they came from.

Click a clip to watch it. It opens in a window as big as Voidrec's own allows, and plays at once. Under the picture is the clip from start to
end, with what happened in it in the colours of the timeline: point at an event to see what it is, click or drag to move through the clip.
The controls and keys are the same as for a game: play, sound, speed, full screen. The arrows at the top (or `N` and `P`) go to the next and
previous clip in the list; if you searched, only through what was found. **Show in game** opens the game the clip was made from and plays on
from where the clip starts. It is greyed out when you no longer have that game. *Rename* and *Delete clip* are there as well.

**Copy file** puts the clip on the clipboard (the button shows it worked): press Ctrl+V in Discord, WhatsApp Web and so on. **Show in folder** opens it
in Explorer. You can also **drag a clip** from the list straight into a chat, an email or a folder, as you would drag
the file itself.

## Storage and clean-up

**Settings > Storage** sets the **games folder** and the **clips folder** (any drive). Left empty, the clips folder is `clips`
inside the games folder. Next to each folder is how much room its drive has left.

**Changing a folder moves your videos there** when you press Save (only Voidrec's own videos, never other files). The settings
say beforehand what will move and whether it fits. To another drive, the videos are copied first, and the originals are
deleted only once every one is there. If anything fails, or Voidrec is closed meanwhile, the move is undone (or finished at the
next start, if every video was there already). A move never runs during a game.

**If the drive of the old folder is missing**, nothing can be moved: new games go to the folder you choose, and the old ones stay on
that drive. When you have it back, choose the first folder again: the old games are there, and the new ones are moved to them.

**Automatic clean-up** (pick one):
- *Keep everything*: nothing is deleted unless you delete it.
- *Keep the latest N games*: after each game, older games are deleted.
- *Use at most N GB*: after each game, the oldest games are deleted until the total fits. Settings warns you if N is more than
  the drive can hold.

The newest game is never deleted, and clips are never cleaned up (nor counted toward the limit).

**Deleting by hand** (a game or a clip) moves the video to the **Recycle Bin**. Restore it there and it is back in Voidrec with
its events. Network drives and USB sticks have no Recycle Bin: there a video is deleted for good, and Voidrec says so before.
Automatic clean-up deletes for good, since it is there to free space; it waits while your videos are being moved to another
folder. Deleting a game never deletes its clips.

## Files Voidrec keeps

- **Your games and clips folders** hold only videos (`<date>_<champion>.mp4`, and clips under their names). You can rename a
  video in Explorer and Voidrec still finds it. A video you move out of the folder disappears from voidrec until it is back.
- **`%LOCALAPPDATA%\voidrec`** (paste that into Explorer's address bar) holds Voidrec's own files:
  - `config.json`: your settings (only what differs from the defaults). You never need to edit it. If you do and make a
    typing mistake, Voidrec goes on with the settings from before until it is corrected; the log says where the mistake is.
  - `library/`: what Voidrec knows about each game (players, events, markers) and clip.
  - `logs/voidrec.log`: what Voidrec did, with every error. The tray menu's *Open log* opens it.
  - `cache/`: pictures and small files. Safe to delete while Voidrec is not running.
- **The Windows registry** (your user only) holds the name and icon for Voidrec's notifications, how to start it when one is
  clicked, and the *Start with Windows* entry if that is on. Uninstalling removes them.

## Updating

**voidrec.exe updates itself** (installed or portable). Shortly after it starts, and then once a day, it asks GitHub whether
there is a newer release. If there is, a line above the recorder status says so, and the tray menu gets *Update to v...* (no Windows
notification for it). Nothing is downloaded until you press **Update**. Voidrec then downloads the new version, checks
that the file is exactly the released one, tries it out, puts it where the old exe is and restarts; the window reloads by
itself. It takes well under a minute on a normal connection.

- Never during a game: the button is greyed out, and an update is dropped if a game starts while it downloads.
- Your games, clips and settings are not touched.
- If the download or the try-out fails, you keep the version you have, and the line says why, with *Try again* and *Download
  page* (to get the new voidrec.exe yourself: quit Voidrec, replace the file, start it).
- If the new version starts but keeps stopping within its first five minutes, Voidrec puts the previous one back by itself.
  The previous exe stays beside the new one (`voidrec.exe.old`) until then.
- If Voidrec keeps stopping later on and a newer release exists, the message about it offers to update.

Settings' bottom corner shows your version and whether it is the newest; **Check for updates** beside it looks right away.

**Run from the source folder** (`Start Voidrec.bat`), Voidrec does not look for updates. Unzip the new version over the old folder. You can leave Voidrec running: it restarts itself with the new files (never during a
game), and installs any new packages first. Your games and settings are not in the folder, so they are kept.

Versions from before December 2026 kept a folder per game. Voidrec converts them by itself on its first start. If your old
version still had `recorder.bat`/`viewer.bat`, close those windows and double-click `Start Voidrec.bat` once.

## The portable voidrec.exe

Double-click `Build Voidrec.bat` (after `Start Voidrec.bat` has run once). It makes `dist\voidrec.exe` and starts it; if Voidrec is
running, it asks you to quit it first. The exe is one file of about 19 MB with Python, every package and ffmpeg inside, so it
runs on any Windows 10/11 PC with nothing installed. Put it in any folder and double-click it.

It uses the same settings and games as the other Voidrec. It updates itself from the releases (see *Updating*), which needs it
to be in a folder it can write to. While running it unpacks about 35 MB into your Temp folder and removes that when it ends. Some antivirus programs
distrust single-file programs made this way; if yours blocks it, allow it.

## Installing

`voidrec.exe` is its own installer, so there is nothing else to download. The first time you open a copy that is not installed,
a card asks: **Install**, or **Keep running from here** (it works from any folder, nothing is installed, and the card
does not come back; *Settings > Startup > Install Voidrec...* offers it again). Installing is per user and needs no
administrator rights. It:

- copies the program to `%LOCALAPPDATA%\Programs\Voidrec`;
- makes a Start menu shortcut and, if you tick it, a desktop shortcut;
- turns *Start with Windows* on, if you leave it ticked (it is off for a copy you only run);
- adds Voidrec to Windows' *Settings > Apps*, which is where you remove it again;
- optionally deletes the copy you started the installer from, then reopens Voidrec from its new place.

It can't be done while a game is being recorded. *Start with Windows* is also in the tray menu and in Settings.
To remove it: *Settings > Apps > Voidrec > Uninstall*. It asks whether to also delete Voidrec's settings and its list of games;
your video files and clips are never touched.

## Problems

- Voidrec restarts itself if it crashes, and shows a message if it keeps crashing.
- To start fresh: *Quit Voidrec* in the tray menu, then `Start Voidrec.bat`.
- **To report a problem:** right-click the tray icon > *Save logs for support*. It makes one zip and shows it. The zip holds the
  logs, a description of your PC (Windows, graphics card, screens, folders, changed settings) and a list of your recent games.
  It has no videos and no player names, and your Windows user name is replaced by `~`. Send it soon: old log lines are
  eventually dropped. Mention your version (tray menu, or the corner of Settings).
- If a recording failed, the viewer says why, and what was recorded is kept in `unfinished` in your games folder. If Voidrec or
  the PC died mid-game, or the games drive was unplugged, it is moved there at the next start, or when the drive is back
  (`video.mkv` plays in VLC; the sound is separate in `audio.mka`).
- If the markers are always a little early or late in the video, adjust `sync_adjust_seconds` in `config.json`.

## Limits

- Events come from League's Live Client Data API: kills, deaths, assists, objectives, players and final scores. Augments are
  not in it.
- Recording needs Windows 10 version 2004 or newer (for the game-only sound) and a graphics driver that supports Windows'
  window capture, which every normal PC has.
- The viewer only answers this PC, and only Voidrec's own page can change anything, so a website you visit cannot delete your games.
