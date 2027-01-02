# Voidrec - notes for Claude Code

Voidrec is a **local League of Legends game recorder and replay viewer** for Windows. It is developed and tested on the owner's
**Windows 10** PC (who mostly plays ARAM Mayhem); it may be shared with other players later, so keep it general.
It records every game by itself (no OBS: ffmpeg films the game window), logs events from League's Live Client Data API, and serves a local web viewer - all in one
background app with a tray icon that starts with Windows.
The owner is not a programmer: explain outcomes in plain words, keep replies short, and when a UX question has a standard,
obviously-best answer, implement it; if not, do the simplest thing and say so. They give feedback in rounds and like it when
every point is answered (fixed, or explained why not).

## Layout
- **Where things live**: code in `C:\Users\j-one\voidrec` (development; the exe's folder when packaged = `config.ROOT`); everything Voidrec
  creates while running is in the **data folder** `config.DATA` = `%LOCALAPPDATA%\voidrec` (`config.json`, `cache/`, `logs/`), the
  standard Windows place; env `VOIDREC_DATA` moves it (the tests set it to their throw-away copy). The same data folder serves
  the dev app and the exe (one copy only, one lock). The games/clips folders are wherever Settings says (the owner: `X:\voidrec\games`);
  the default for a new user is `Videos\voidrec`; relative paths in config.json are relative to the data folder. No Start-menu entry
  is made on purpose (that is for the installer, later); the start-up (Run key) entry is.
- **Running it**: `Start Voidrec.bat` -> `app.pyw` -> `voidrec/launcher.py` (stdlib only): one copy only (lock file in `cache/`),
  installs requirements.txt when it changed (stamp `cache/packages.ok`), then supervises the app process `voidrec/app.py`
  (recorder thread + viewer server + tray in one process). The app restarts itself (exit code 75) ~3 s after any
  `voidrec/*.py` / `app.pyw` / `requirements.txt` change, **only while idle** (no game, no clip export); a change to
  `launcher.py`/`app.pyw` makes the launcher replace itself (76). Crashes are restarted with back-off. Log: `logs/voidrec.log`.
  So after editing code there is nothing to restart by hand; `web/` is served fresh (F5).
- `voidrec/oldname.py` - the app was called **lolrec** until Dec 2026: at start its data folder `%LOCALAPPDATA%\\lolrec` is renamed to `voidrec` (never while the old one runs) and its start-up entry removed.
- `voidrec/tray.py` (ctypes Shell_NotifyIcon, no packages; also `WindowIcon`, once a second, for Voidrec's window: 16/32 px
  icons for the title and old-style Alt+Tab, and for the taskbar (24 px) an `.ico` of every size (`icon.file()`, kept in `cache/`) named in the window's
  `AppUserModel` settings - one 32 px icon shrunk into 24 was blurry, one 24 px icon stretched in Alt+Tab too), `voidrec/icon.py` (icon drawn in code: tray, exe icon, favicon),
  `voidrec/winsys.py` (Run key `HKCU\...\Run\voidrec`, message boxes, Voidrec's own window = Edge/Chrome `--app` with a profile in `cache/window` of the data folder),
  `voidrec/status.py` (recorder state -> tray + `/api/status` + the viewer's bottom-left line + notifications).
- `voidrec/pins.py` - the shortcut Windows itself writes of Voidrec's window at the **first right-click on its taskbar button**, pinned or
  not (`%APPDATA%\Microsoft\Internet Explorer\Quick Launch\User Pinned\ImplicitAppShortcuts\<number>\Voidrec.lnk`, with the window's id,
  icon and start command of that moment), and keeps for good. The button of every later window with that id gets the *shortcut's*
  icon: when its file is gone the button is a blank page (the owner's, Dec 2026: `icon.file()` deleted the file of the drawing
  before). So old icon files stay, and at every start `tend()` gives these shortcuts today's icon and the installed program;
  uninstalling removes them (`forget()`). Only shortcuts with our id are touched. Do not change the id `Voidrec.Window`: a pinned
  button would no longer belong to the window. Windows can be one window late in noticing a changed shortcut.
  `test_pins.py` works in a folder of its own (`VOIDREC_TEST_PINNED`) and has Windows draw the shortcuts' icons in memory. That the
  real button follows was checked with real clicks on 2026-12-27; the owner wants no test that uses the real taskbar or mouse.
- `voidrec/notifications.py` - Windows' notifications (WinRT "toasts" through ctypes, no packages; Dec 2026). A click, on the pop-up or
  up to 3 days later in Windows' notification panel, arrives as a COM call to Voidrec's own class, with the game's id **and with the
  right to bring the window to the front**. If Voidrec is not running, Windows starts it first (`LocalServer32` = the start-up
  command, + `-Embedding`) and waits up to 30 s for the class; so also while the app restarts. `App.open_viewer` then waits for the
  viewer's server. Registry (HKCU `Software\Classes`: `AppUserModelId\Voidrec`, `CLSID\{...}`): written at every start, removed by
  `forget()` when uninstalling; no Start-menu shortcut is needed. When it cannot be used (Windows refuses, or Voidrec was started
  as administrator, which Windows' desktop cannot call), the tray icon's older kind is shown instead.
- **Logs are how other people's problems get debugged** (`util.log`, `voidrec/diag.py`: PC description, crash hooks, the support zip).
  Anything that waits, gives up, retries or swallows an error must say so in the log (on change, or every so often - not on every
  poll): an `except` that stops nothing calls a `util.Failures` (each error once), never `pass`. The launcher's own output goes nowhere:
  `util.log_to` sends what update.py logs there into the log. Never log summoner names or the game's command line.
- `voidrec/capture.py` - the built-in recorder (replaced OBS). Video: ffmpeg `gfxcapture` (Windows Graphics Capture) of the League
  window (found by process name with ctypes) -> hardware H.264 (NVENC -> AMF -> QSV -> libx264; the one that worked is
  remembered in `cache/encoder.txt`) -> `video.mkv`. Sound: only the game's own - Windows 10 2004+ "process loopback" of League's process tree (`voidrec/procaudio.py`,
  ctypes/COM, no package; the target is the owner of the filmed window), **32-bit float** -> `voidrec/soundfix.py` -> a second
  ffmpeg -> `audio.mka`. Every piece is put where Windows' own time stamp says (the same clock as `time.monotonic()`), so a
  piece read late, lost, or after a reopening keeps its place; silence Windows does not send is filled in by the clock,
  `SOUND_FILL_BEHIND` (0.25 s) behind it. The reading thread runs at time-critical priority: at normal priority a busy PC (a
  full test run) made it read up to 0.2 s late, and the sound ended up to 0.17 s out of step with holes (Dec 2026,
  `test_mend.py` reproduces it). Each reopening leaves ~40 ms (switch + ~30 ms of silence a new capture starts with); tried and
  no help: reading the old capture after Stop, starting the new one before the old is released (Windows refuses). No fallback to the speakers: if it
  fails, `Capture.audio_problem` says why, the game is saved without sound and the viewer shows a warning.
  **Windows' per-program capture breaks up once it has been open a while** (found Dec 2026, reproduced with a test tone, no game):
  Windows hands the sound over on the PC's clock, the program produces it on the playback device's. When the two have drifted
  apart by the capture's slack (~30 ms), ~10% of the 10 ms pieces come as silence or as the sound of 200 ms before (the capture
  is a ring of 20 pieces, whatever buffer is asked for), and from then on the sound is 200 ms late. The owner's Corsair USB headset
  (105 ppm off): after 4-10 min, in every game; their onboard speakers (4 ppm): hardly ever - **a game recorded through the
  speakers proves nothing**. As 16-bit it was full-scale noise; OBS (whole headset) never had it. Tried and no help: another
  buffer size, polling, reading later (unread sound is dropped), reading the ring's memory again later (reused within 100 ms).
  So `ProcessSound` opens the capture anew every `RENEW_AFTER` (20 s: it then takes a device 10x as far off as that headset to
  break it). Only one per program can be started, so Windows is asked for the new one first (the old one records on), then old
  closed + new started with a short `sys.setswitchinterval` - without those two the gap is 0.1-0.2 s under load instead of
  ~0.01 s. `soundfix.Mender` smooths over that and any other gap of up to 100 ms (the sound goes to ffmpeg 250 ms late), and a
  gap where the capture was being opened anew (`ProcessSound.reopened`) up to 250 ms: with the processor 90% busy, Windows now
  and then starts the new capture ~70 ms late (Dec 2026; it refuses to get one ready while the old one runs). If gaps
  still pile up (`BREAKUP_GAPS` in `BREAKUP_SECONDS`), it is opened anew at once and the log says "breaking up". The log's sound
  line counts the renewals and the gaps. A reopening costs ~0.5 ms of processor time, but **Windows leaks 2 handles every time a
  capture is started** (any flags, any thread; asking for one without starting it is clean): `app.py` restarts itself while idle
  once `HANDLE_LIMIT` have piled up. On stop both are joined into
  `video.mp4` with `-c copy` (audio shifted by `audio_t0 - rec_start`) **while the game is on** (`voidrec/livejoin.py`, Dec 2026):
  30 s in (`LIVE_JOIN_AFTER`) a third ffmpeg starts reading both growing files through two Windows pipes that Voidrec fills
  (overlapped `_winapi` pipes; the pipe wait must be started by the thread that waits, Windows cancels a thread's I/O when it
  ends) and writes `joining.mp4`; on stop the pipes close and it is ready in ~0.2 s (~0.5% of a core, no GPU). The raw files
  stay the safety net: if the picture was restarted, the sound started/stopped, the joiner failed, its file stays locked (an antivirus:
  `util.when_free` waits 2 s), or `rec_start` moved by more
  than `LIVE_SHIFT_TOLERANCE` (15 ms; early in the game the join simply starts over), it is joined at the end as before (a copy,
  ~5 s per GB on the owner's X: = SMR hard disk), in one pass: room for the index is kept at the front (`-moov_size`;
  `+faststart`, the fallback, writes the file twice). `rec_start` ignores ffmpeg's last progress report (after `q` the
  B-frames are flushed and out_time jumps: before Dec 2026 that put sound and markers ~2 frames late).
  **Picture size** = the game window's own size (the owner's choice, Dec 2026: whoever plays at a lower resolution
  needs those resources), never enlarged; `video_height` (0 by default) only scales a taller window down; never wider
  than `MAX_WIDTH` 4096 (H.264 hardware limit).
  **Smoothness and quality** (`voidrec/quality.py`, Settings > Recording; Dec 2026): 50 fps is the default (the owner's choice),
  *Smaller files* / *Normal* / *Sharp* are quality 48 / 36 / 25: the owner's picks by eye (2026-12-27; 26 passed for Sharp too, 25 is what they already used; one whole 1440p game at 32
  qualities from 16 to 51 beside the same game at 15; not judged at 1080p). The rule, always the smallest file where: Smaller files looks worse but
  does not annoy, Normal shows no difference while it plays, Sharp none when paused. The names and their numbers are only there. The bitrate
  ceiling follows both by itself (`weight`: at 1080p and 50 fps 2.1 Mbps, 7.4 and 23.8; 10 for 30 fps and quality 30) and grows
  with the pixel count; a `video_bitrate_mbps` in config.json wins. AMF and QSV aim for 60% of it, so there both choices work
  through the bitrate alone. libx264 never gets more than 30 fps: `Capture.fps` is what is really recorded (use that, never
  `video_fps`), and `cache/last_encoder.txt` (whichever encoder recorded last; `encoder.txt` is only the one to try first) tells
  Settings, which then shows 30. Numbers in config.json that are none of the choices get a choice of their own and are only replaced
  when the user picks another.
  **Cost and size** (measured Dec 2026, RTX 3070, 144 Hz, at 1080p): NVENC p4 constant quality with a ceiling, with B-frames + temporal AQ (`h264_nvenc_basic` without them for old cards). **Not p6 +
  spatial AQ**: at 1440p with the card busy that made recordings choppy (12% repeats; each alone was fine) - check a change here
  under load: a full-screen WebGL page that keeps the card at ~75 fps and shows its frame number, recorded
  like the app, then count the frame-number steps (an idle-card benchmark says nothing). Same test at 1440p: 30 fps
  0% repeats, 50 fps 2-3%, 60 fps 10% (choppy; the pacing patch's hold mode is off above 33 fps) - the owner records at 50.
  **50 fps on a 60 Hz screen is uneven** (measured 2026-12-26 on the owner's second screen, 59.95 Hz, idle card, a small window
  redrawn at every refresh): the pictures are 1,1,1,1,2 refreshes apart, so ten times a second one step is twice as long, and
  1.7% are repeats. 30 fps there: an even 2,2,2. At 144 Hz 50 fps goes 3,3,3,3,3,3,2, no repeats. The owner
  finds it smooth and keeps 50 as the default (2026-12-27).
  **GB per hour** (measured 2026-12-25 on the owner's 62 games: RTX 3070, all ARAM Mayhem; sound and index included): 30 fps at
  quality 30 (the defaults then) takes 2.3 at 1080p (half of what it was before these settings, same look) and 3.9 at 1440p, a quiet game 10% less, a busy one up to
  15% more; the owner's settings (1440p, 50 fps, quality 25, 20 Mbps) 9.5 (8.2-11.1). 50 fps is 1.4x 30 fps, 60 about 1.55x (continued
  from 12.5, 25 and 50), quality 25 is 1.7x quality 30, and that rule holds within 10% from 16 to 51 (one whole 1440p game at 50 fps, 2026-12-27: 0.8 GB at 48, 2.8 at 36,
  8.6 at 26; `gb_per_hour` says 0.8, 2.9, 8.4). A second whole game (2026-12-27, recorded by v0.81 at Sharp: 9.4 at 1440p), encoded again at Normal: 2.5, scaled to 1080p 1.5; the published 2.9 and 1.7 were kept. How: 2 s blocks (one GOP) spread over every game, encoded with
  `_encoder_args`, set against the same blocks' sizes in the mp4's index (+-0.5%); encoding a recording again comes out 2-3% smaller
  than filming live. Checked against games really recorded that way (8 at 1080p with those defaults: 2.0-2.2, calmer games; one at
  1440p): within 4%. Same day after (36 pieces of 10 s from 12 of those games, the bitrate limit off): the busiest 2 s need at 1080p
  7.5 Mbps at 30 fps and quality 30, 11 at 50 fps, 19.4 with quality 25 too (1440p: 12.2, 18.6, 32.2), so the limits of 10, 14
  and 23.8 leave them alone; at 50 fps the old 10 did not. `h264_nvenc_basic` makes files 1.1x as big, libx264 as we use it ~0.85x. Not measured: AMD, Intel, other modes, a game *played* at 1080p (these were 1440p windows scaled down; one is
  estimated 3%, at most 10%, bigger). Windows 10 hands a capture one picture per screen refresh: our ffmpeg is patched
  (`tools/ffmpeg-build/gfxcapture-pacing.patch`) to take only what is needed; unpatched ffmpeg (running from source with imageio's)
  costs a little more. What is left is Windows itself compositing a captured game (~6% fps when the card is flat out and the game
  was presenting straight to the screen, ~1% when it was composited anyway, 0 with a frame cap and headroom). Tried and not
  better: Desktop Duplication (same cost), GPU priority, HEVC (4% smaller than this H.264, less compatible). The monitor must be
  awake when measuring (asleep, Windows composes at 64 Hz and the numbers flatter). ffmpeg's `out_time` counts in decoding order,
  so with B-frames `rec_start` is corrected by `REORDER_FRAMES`. libx264 holds back far more (its look-ahead and one picture per
  thread: 16 + threads, `_held_back`; until Dec 2026 only 2 were allowed for, and sound and markers were up to a second off when the
  processor recorded), so its number of threads is always given. Every ffmpeg/PowerShell the app starts needs its own
  `stdin` (`DEVNULL`/`PIPE`): under the launcher Voidrec's stdin is a pipe it is reading, and an ffmpeg that inherits it
  freezes (games stuck at "Saving..."). If the video ffmpeg ends while the game is on, a new part (`video.1.mkv`) is started
  and the parts are joined with the concat demuxer. Recordings are never deleted on failure (game folder, or
  `<library>/unfinished/<id>/`; also a finished video that the game cannot use, `Capture.keep`), and once the video is in the games
  folder the game has it, whatever fails after that (`Session._save_video`; `test_save.py game`). The game's time alone is contact with
  the game: if only its list of events cannot be read, the whole game is recorded, without events. `rec_start` (monotonic time of video second 0) comes from
  ffmpeg's `-progress` reports. Files live in `<library>/.recording/<stamp>/` meanwhile. ffmpeg runs at normal priority (it uses ~4% of one core at 1440p50 with NVENC, and below normal it can be late when the game
  kept the processor busy; libx264 stays below normal) and
  inside a Windows job object, so it dies with Voidrec. Facts learnt the hard way: `scale_d3d11` fails on this PC (so scaling is
  done by gfxcapture's own `width/height`); NVENC from BGRA converts with BT.601 *limited* range but ffmpeg tags the stream as RGB,
  which browsers cannot read -> `setparams` re-tags it; off-screen windows and minimised windows cannot be captured.
  Test modes (env `VOIDREC_TEST_CAPTURE`): `fake` = a generated picture + silence (set by `tests/common.py`), `none` = no window.
- `recorder.py` / `voidrec/watcher.py` - waits for a game (League process on the loading screen, or the API), starts a `Capture`,
  runs a `Session` (`voidrec/session.py`), stops when the game is **left** (end screen closed), prunes old games.
  Replays are recognised by the `.rofl` file on the game process's command line (`proc.watching_replay`, confirmed on a real
  replay); League's `/replay/playback` answers only with `EnableReplayApi=1` in game.cfg (off by default). **Never ask for
  more than `PROCESS_QUERY_LIMITED_INFORMATION` on the game** (anti-cheat; the README promises no memory is read): psutil's
  `cmdline()` asks to read memory, so it is not used.
- `voidrec/clientresult.py` - Win/Lose from the League client's local API (its `lockfile`; match history) - **only** when the
  game closed without `GameEnd` (the owner's rule; clicking Continue early closes it within a fraction of a second). Unofficial
  Riot API: declare it when registering for release. The "Game saved" notification waits for the answer (and comes anyway
  without one). At start, games without a result are looked up once (`resultAsked` in the record: never again; not set if
  the client never answered or another account is signed in) - the owner's rules. Never log the lockfile's password. Tests: `VOIDREC_TEST_LOCKFILE`.
- `voidrec/analyzers.py` - turns events into timeline markers (`kill`, `death`, `assist`, `kill_other`). Adding a marker
  type = one `@analyzer` function; **bump `ANALYSIS_VERSION` whenever analyzer output changes** (games are re-analyzed on start).
  Multikills come from the game's own `Multikill` events (fake games in tests must send them), never from kill timing.
  **A multikill is one event** (the owner's choice, Dec 2026; until then `multikill` was a type of its own, gold and with a button, and
  each of its kills was there as well): a `kill` / `kill_other` marker with `tEnd` and `tier` in place of its single kills, so it
  shares their row, colour and button. It is ordered by its first kill: what happens during it comes after it, also at the very same
  moment. My own death or assist in *somebody else's* multikill keeps its marker (417 deaths and 653 assists in the owner's 80
  games). The number on the *Kills* button counts kills, not markers: it is the K of the K/D/A.
- `voidrec/names.py` - readable names for monsters/turrets/minions (`SRU_Red.8.1` -> Red Brambleback), and which of the game's
  pictures shows them (`GAME_PICTURES`, `picture()`: turrets/minions blue = your team's, red = the enemy's, as the game
  does; the red side's last ARAM turret `Turret_TChaos_L1_P0...` is purple for both teams, as in the game).
- `voidrec/storage.py` - library listing/summaries, retention (one rule: keep everything / latest N games / at most N GB; oldest
  first; the newest game and clips are never deleted), delete, usage.
  Deleting **by hand** moves the video to the Recycle Bin (`winsys.recycle`) and keeps the record, marked `deleted`, so a
  restored file brings it back; automatic clean-up deletes for good. Network drives and USB sticks have no bin (`winsys.has_bin`): the
  page says before that the video will be gone (`S.bin`), and it is deleted with its record. **Never give `SHFileOperation` "no
  questions" (0x10)**: where there is no bin Windows then deletes for good without a word, also with "ask if it cannot go there"
  (0x4000); every version until Jan 2027 did, and said "moved to the Recycle Bin". Without it Windows asks; No = 1223 and "aborted"
  (`Declined`), a locked or protected file is another error (tried with `\\localhost\C$`, as `test_window.py` does). **The user's folders hold only videos**
  (`<games>/<id>.mp4`, `<clips>/<name>.mp4`); records and thumbnails are in `config.DATA/library/{games,clips}`. A record is
  shown only while its video is in the current folder (found by name, else by size = renamed; then only among the files no other record
  has, `VideoFolder`: clips of the same seconds are the same size to the byte). `adopt_old_games` /
  `clips.adopt_old_clips` move the pre-Dec-2026 layout (`<id>/game.json` + `video.mp4`; clip `.json`/`.jpg` beside the video).
- `voidrec/move.py` - a new games/clips folder in Settings **moves Voidrec's own videos there** (never other files). Same drive:
  rename; another drive: copy all (`*.voidrec-move` until complete), then switch config.json, then delete the originals; a
  failure (or a crash: journal `cache/moving.json`, `recover()` at start) undoes it before the switch; once the journal says "delete",
  `recover()` finishes it instead: config.json, the records, then the originals. Checks room first
  (+1 GB), waits while a game is recorded or a clip made, rescans afterwards; deleting/renaming/new clips are refused while
  `storage.MOVING` is set, and the automatic clean-up waits (`prune`). A game that ends after the switch is saved in the new folder (`Session._store_video`).
- `voidrec/version.py` - the version is `0.<number of commits>` (`+` = uncommitted changes), from git when run from source,
  from `version.json` that `build.py` puts into the exe. Shown in the Settings corner, the tray menu, `/api/status`, the log's first line.
- Low disk space: `Watcher.check_space` notifies (tray) when the games drive has < 20 GB free, and again when the next game may not
  fit, at the recorder's start and after each saved game (never mid-game), once per level; the same marks as the Settings drive
  note. How many hours still fit and what the next game may need come from the last five games' real sizes (`storage.game_sizes`;
  a fixed 2 GB an hour was five times too little for the owner's settings): twice the biggest, because a game is on the drive
  twice until it is saved (the raw recording and `joining.mp4`), and never less than 3 GB.
- **The games folder cannot be used**, most likely because its drive is not connected (Dec 2026; before that Voidrec said "waiting for a
  game" and then recorded nothing, without a word). `storage.folder_problem`: `"drive"` (not there) or `"folder"` (Windows does not
  let us in, or does not let us write). `Watcher.check_folder` looks every 5 s while League is open or something is wrong - never
  while nothing is going on, that would keep a sleeping disk or a network drive awake - and sets `status.set_folder` (the tray, the
  window's bottom-left line). Notifications: when League is open and it has been so for 10 s; when a game starts all the same
  (`_start_capture` then waits for the folder as long as the game is on, and records the rest); when it is back. A folder that Windows
  did not let us write to is not tried again for a minute, whoever asks - the recorder, Settings (`storage._write_to`): Windows'
  "Controlled folder access" tells the user about every try. The window: `showAway` in app.js (the lists' 503 answers carry `folder`), it goes back to the game that was
  open. Settings opens all the same; another folder chosen then is simply used and the games in the old one stay there
  (`_without_moving` in server.py); choosing the first one again moves the new ones to them. **Voidrec never picks another
  drive by itself** (agreed with the owner: it could fill up the Windows drive unasked). Unplugged in the middle of a game:
  `Capture.trouble` says so after 3 s, the game's events are saved, and `tidy_up` finds the raw recording when the drive is back.
- `voidrec/install.py` - the exe is its own installer (Dec 2026; owner's picks: no separate setup, per user, *Start with Windows* off
  unless chosen). First open of a copy that is not installed -> `#dlgInstall` card (Install / Keep running from here, remembered in
  `cache/install.declined`); Settings > Startup has "Install Voidrec...". Install = copy to `%LOCALAPPDATA%\Programs\Voidrec`,
  `Voidrec.lnk` Start menu (+ desktop) made with PowerShell/WScript.Shell, HKCU Uninstall entry (`voidrec.exe --uninstall`),
  `start_with_windows`, optional delete of the downloaded copy (`cmd` loop), then `--supervise --open --handover` of the installed
  copy and quit. `--uninstall` asks (Yes/No; then delete settings? default No), asks a running Voidrec to quit via `/api/quit`, removes
  it all, never the games/clips folders: they can be *inside* the data folder (a path without a drive in config.json; Settings refuses
  one since Jan 2027), so `remove_data` deletes only what Voidrec itself makes there, and no video. What is new in the data folder has to
  be added there. `start_with_windows` default is now False (CONFIG_VERSION 7 keeps True for existing
  configs); `winsys.sync_autostart` leaves the Run key alone while a portable copy runs beside an installed one. Tests:
  `test_install.py` (real copy into `VOIDREC_INSTALL_DIR`, the rest to the desktop log). **Not provable by tests, check by hand:**
  real shortcuts, the Apps & features entry, the hand-over, uninstall of the real installed exe.
- `voidrec/update.py` - voidrec.exe updates itself from the repo's Releases (never from source; never anything during a game;
  under the tests only with `VOIDREC_TEST_UPDATE_URL`, a 127.0.0.1 stand-in). The app looks after start and daily (or at once: *Check for
  updates* in Settings). Versions are written with a "v" wherever a person reads them (the owner's choice); the stored number
  (`version.json`, `latest.json`, Apps & features) stays bare - installed copies parse it. A click
  downloads `voidrec.new.exe` beside the exe, checks size + SHA-256, runs `--selfcheck`, exits 77; the launcher renames exe ->
  `.old`, new -> exe, starts it; `.old` goes after 5 minutes of running, comes back after 3 crashes before that. **In the
  launcher, everything a swap needs is imported before the first rename** (a one-file exe cannot import after its file moved;
  `test_package.py` catches it). Never rely on killing a one-file exe (that ends only its bootloader): rename it aside.
  Releases: `.github/workflows/release.yml`, run by hand, makes a draft; the owner publishes. It downloads the slim ffmpeg
  from a pre-release named in `.github/ffmpeg-release.json` (change both after rebuilding it) and installs
  `.github/constraints.txt` (keep in step with this PC's packages). Steps: `docs/developing.md`, "Releasing".
- `voidrec/licenses.py` - Settings > Licenses, one part (name, version, license in short, text) for each program: `THIRD-PARTY.txt` (ffmpeg), `LICENSE`, `THIRD-PARTY-PYTHON.txt` (Python and the
  libraries built into it; by hand, check it when Python's version changes) and the packages' own license files, collected at
  every build. A new package in the exe must be added to `PACKAGES` there; `build.py` stops otherwise.
  The window (`#dlgLicenses`, Dec 2026) has a row for each, which unfolds its text as it was written: fixed line breaks, up to 80
  characters, so the window is as wide as that and each text is centred by where most of its lines end (`textWidth` in app.js; one
  long text at the left of a wider window looked lopsided). `test_buttons.py` measures it at every zoom step.
  An open license has the list to itself (the owner's choice, 2026-12-30): its row at the top, its text under it, the other rows gone
  until it is folded again. With the others below it, Voidrec's text could be scrolled away altogether: the window is as tall as all the
  rows, so what was left looked like a folded list with one arrow down. Lines of our own in
  `THIRD-PARTY.txt`: at most 78 characters; its underlined headings are the rows (`THIRD_PARTY` names their licenses).
- `voidrec/clips.py`, `ffmpegutil.py` - frame-accurate clip export (ffmpeg bundled via imageio-ffmpeg). Balanced/Best are CRF with a
  bitrate ceiling taken from that stretch of the recording; "fit under N MB" is a limit, not a goal (two-pass only if needed).
  `run_ffmpeg` runs at below normal priority (a clip can be made while a game is played) and in Voidrec's job (it ends with Voidrec).
  "Show in folder" is `explorer /select,"<path>"` with the path always in quotes (unquoted, a comma ends it: This PC opened).
  Not `SHOpenFolderAndSelectItems`: the owner uses File Pilot for folders, and it then opens File Pilot without selecting the
  file and gives up after 20 s (E_ABORT).
  **A clip's name is its file's name, exactly as typed** (the owner's choice, Dec 2026; until then only letters, digits and . _ -):
  `check_name` takes whatever Windows allows - also a full stop at the end, since ".mp4" follows - and refuses the rest with a reason
  (`BadName`); it never changes a name. Typed or pasted, the nine characters Windows refuses do not get into the field (`NOT_IN_NAMES` in
  app.js), as in Explorer, and `#nameTip` says so at the field, also what the server refuses: it lies over the page, so nothing
  moves. The whole path is at most 259 characters in Windows' count (an emoji is two; `storage.name_room`), also on a PC set up for longer
  ones, as this one is: Explorer cannot open those. So any `[ ] % & ' ,` can be in a clip's path: no `glob` with it.
- `voidrec/filedrag.py` - dragging a clip out of the window as a real file drag (the page cancels its own `dragstart` and
  posts `/api/clips/<id>/drag`; `SHDoDragDrop` on a thread whose input is joined to the window's, while the button is held).
  Copy only, never move. Tests only log it; the real thing needs the real mouse (checked by hand).
- `voidrec/icons.py` - champion icons from Riot Data Dragon, and turret/minion/monster pictures from Community Dragon (fan-run
  copy of the game's files; Data Dragon has none), cached in `cache/` by the server (the browser never contacts Riot).
  A picture on disk is served without waiting; a download waits only for one of the same picture (one slow download used to
  hold up every icon, also those on disk). A server that does not answer is left alone for a minute (`_get`): one time-out of 8 s,
  not one for each champion.
  Nothing of Riot's is kept in the repo. `py tests/check_cdragon.py` (by hand, needs the internet) checks the paths still exist.
- `voidrec/config.py` - defaults + migration (`CONFIG_VERSION`). `config.json` (in the data folder) is the user's file: never commit or overwrite it.
  It holds only what differs from `DEFAULTS` (plus `library_dir`), so changed defaults reach everyone; an empty `clips_dir`
  means "inside the games folder". With a typing mistake in it `load_config()` gives the settings from before (and logs it once), so nothing
  that uses it needs care of its own; saving is refused (`ConfigError`), and only a Voidrec that starts like that stops.
- `voidrec/server.py` + `web/` (`index.html`, `style.css`, `app.js`, vanilla JS, no build step) - the viewer on
  http://127.0.0.1:8765 (`viewer.py` runs it alone, for development/tests).
  Security: Host must be localhost, everything that is not a GET needs header `X-Voidrec: 1` and a matching Origin, and nothing under
  `/api/` answers a page of another website (`Sec-Fetch-Site`). **A GET never looks at a folder that the request names**: any website can send
  one, and with `\\its-server\x` Windows signs in there with the user's password (scrambled). That is why `/api/folders`, which changes nothing, is a POST.
- League, and a Voidrec that is already running, are on this PC: ask them without the PC's proxy (`trust_env = False`,
  `launcher.ask_viewer`; never `urlopen` or plain `requests` for 127.0.0.1). Until Jan 2027 no game was recorded on a PC with a proxy.
- `tools/ffmpeg-build/` - builds our own slim ffmpeg (~11 MB instead of 105 MB: only the filters/codecs/formats Voidrec uses; MSYS2,
  see its README) into `build/ffmpeg/ffmpeg.exe`; `build.py` prefers it. If Voidrec starts using a new ffmpeg feature, switch it on in
  `build.sh` and rebuild (symptom: "no such filter/decoder"). Env `VOIDREC_FFMPEG=<exe>` makes the app and the tests use a particular
  ffmpeg. The measuring tests (signalstats) use the complete imageio one.
- `Build Voidrec.bat` - the owner's double-click build (asks to quit a running Voidrec, runs `build.py`, starts the exe).
- `build.py` - builds the portable one-file `dist/voidrec.exe` (PyInstaller `--onefile --noconsole`; Python, packages, `web/`,
  `ffmpeg.exe` and a `voidrec.marker` inside; `requirements-build.txt`). Packaged, `config.FROZEN` is true: `ROOT` is the exe's folder (nothing is written there), `BUNDLE` (= `sys._MEIPASS`) holds `web/` and `ffmpeg.exe`; no pip step; nothing watches
  files. The launcher's child is `voidrec.exe --run-app` (dev: `app.pyw --run-app`; `winsys.launch_command` builds every such command:
  start-up entry, child). Detached copies are started with `PYINSTALLER_RESET_ENVIRONMENT=1` (else they would
  share the unpack folder of a parent that exits). A killed exe leaves a `_MEI*` folder (~35 MB) in Temp; the launcher removes the
  leftovers that contain `voidrec.marker` and are not in use. Never run a built exe on the real desktop from tests/scratch without
  the `VOIDREC_TEST_*` variables (it would register itself in Windows start-up and use the real data folder). Also: Windows calls the null device
  a console, so start the exe with a pipe (not DEVNULL) to test the double-click path.
- `TODO.md` - things agreed with the owner but not done yet; remove an item when it is done.
- `PLAN-native-app.md` - what is done and what is left on the way to an app that just works (tray app, own capture, own window are done; an installer is the main open item). User docs, **update them with every
  user-visible change**: `README.md` is the GitHub front page for first-time visitors (what it is, pictures, features, install,
  basics, FAQ) - keep it short; the details go in `docs/guide.md` (the full user guide) and developer matters (config-only knobs,
  analyzers, tests, building) in `docs/developing.md`. The pictures are in `docs/screenshots/` (public on GitHub): taken from real
  games, with **every summoner name and the chat blurred** (the owner's too; names also show above the health bars); keep it that
  way when retaking them.

## Key facts
- Video time = game time + `video.offset` (median of poll clock time minus gameTime, minus the video's `rec_start`). Recording starts on the
  loading screen, so the timeline domain starts at game second 0.
- Opening Voidrec (tray, notification) always reuses an open window (`winsys._focus_viewer_window`).
- **A clicked notification must reach Voidrec through COM** (`notifications.py`); nothing else brings the window to the front (all
  tried with real clicks, Dec 2026). With the tray icon's own notifications (`Shell_NotifyIcon`, used until then) a click in the
  panel is not passed on at all, and after one on the pop-up Windows 10 keeps that notification the active window, even once it
  has slid away, and refuses `SetForegroundWindow` (Voidrec's taskbar button only flashed). No help there: joining the front
  window's input, an Alt press, an empty input, a hotkey of our own, `SwitchToThisWindow`, minimising and restoring,
  `NOTIFYICON_VERSION_4`, asking on the tray's own thread, waiting, taking the notification back, Escape. A newer notification
  for which Windows starts a program (`activationType="protocol"`) is refused just the same. A window that has to be opened first
  does not come to the front by itself, not even with `AllowSetForegroundWindow` for Edge: `open_viewer` waits for it and brings it.
  After any change here: `py tests/check_notification.py` (by hand: it uses the real mouse for about a minute; `popup` or `panel`
  for half of it). Windows shows one pop-up at a time: one that stays (the Claude app's do) holds up the others until it is dealt
  with or the panel is opened. **No pictures in a notification**: since an experiment on the owner's PC (a close message to
  Windows' notification window: never do that) Windows draws nothing at all of every third one with a picture, which the older
  kind always has, and always draws those without (28 of 28); so a problem has a sign in its title instead.
- A game that was just saved opens
  in the viewer by itself (without bringing the window up), and so does clicking its "Game saved" notification:
  `status.request_show` -> `show` in the status -> app.js `useStatus`. The page hears of every status change at once: it keeps
  the event stream `/api/status/events` open (`status.wait_change`; the browser reconnects by itself after a restart), and
  `loadStatus()` looks once (on window focus; tests call it too). There is no polling of the status any more.
- **Opening a game draws everything in its final place at once** (`openGame` in app.js; Dec 2026). The video's length (`S.len`), its
  shape (`setShape`) and where it starts come from the game's record (`video`: `duration`, `width`, `height`, `offset`), never from
  the `<video>` element: that knows them only 60-180 ms later, and everything moved then - the timeline by up to 4 px (the video
  runs 3-4 s longer than the game), and in a tall window a game of another shape pushed all that is under the video 120 px down.
  The browser's own length counts only when it is more than 0.1 s off (a video cut with another program; on the owner's games the
  two differ by at most 4 ms). What an older version did not write down, `/api/games/<id>` looks up once, when the game is opened
  (`_look_at_video`, ~0.1 s). `test_ui.py` holds the video back and looks at every frame.
- **The window's contents appear in one go** (`.opening` in style.css, taken away at the end of the start in app.js; Dec 2026): when the
  first game is drawn, the lists and the storage text are there and the status has been looked at once - 0.25 s after the page
  starts to load with the owner's 82 games, 0.4 s the first time. Shown as they came, the header said "No games yet" until the
  games were listed, the left column then widened for its rows (320 -> 383 px) and pushed everything aside, and the line above
  Settings moved up 28 px. After a second whatever is there is shown. The header claims nothing before the games are known
  (`firstLook`); if they cannot be read (the games folder's drive is not there: 503 with the reason, `_missing_games_folder`),
  it says so and looks again every 10 s.
- **"Only the action"** (Dec 2026, `ACTION` in app.js; key A): plays from one of my kills / deaths to the next. `actionParts` (pure: markers +
  length of the video -> parts) works from the marks the Show filters let through, so every gold part belongs to a mark one can see;
  `drawParts(el, from, to)` draws them on any strip. 8 s before, 5 s after, joined under 5 s: with the clip margins most
  parts were under 10 s and it felt chopped (the owner's 76 newest games: 21 parts, 5.5 of 22 minutes). It is a way of
  watching, like the speed and the volume (the owner's choice, 2027-01-02): it stays on for the next game, and switching it on never
  starts a paused video or moves it (until then it did both); Play then goes to the next part. While the video plays it jumps at once. **What the user does by hand wins**: every seek sets `action.free`, and nothing is skipped until the video is in a part again;
  so a jump is never made twice either, however slow the disk. New code that moves the video needs nothing extra; only a move that is
  not the user's (`openGame`) is named (`action.opened`). A jump takes as long as a click on the timeline, and at most one picture past
  the end of a part is shown (measured with a 4 GB 1440p file). The gold while the button is pointed at is a class set by app.js, not a
  `#main:has(...:hover)`: with that rule every picture of a playing video took four times as long to style (13 -> 52 ms a second).
  **Why a jump is instant** (2027-01-02; the owner saw it stand still): recordings have a complete picture every 2 s exactly (`-g`; all of the
  owner's 75), and the browser works through everything since the last one, also from memory: up to 440 ms at 1440p, 490 from the hard disk, 1.1 s
  with that disk busy. So `startFull` moves each part's start to the nearest complete picture (7-9 s before the kill instead of 8): at most 49 ms. And
  `ahead`, a second, unseen `<video>`, waits at the start of the next part, so that it is in memory: with the disk busy 14 ms instead of 75.
  libx264 gets `-sc_threshold 0`, or it would put complete pictures elsewhere (its older recordings just jump as slowly as before). Whatever lets go of the
  video (`unloadVideo`) must let go of `ahead`, or Windows cannot delete or move the file. To measure: a real Edge, and a recording not read
  lately (also the disk has a memory of its own). Tests with parts of a second set `ACTION.full` to 0.
- **Full screen** (Dec 2026; the owner's pick was a slim bar; the clip window's player does the same with the same code, `#dcPlayer`): `#vidcol` goes full screen, and `#fsbar` in it, which is no box at all in
  the window (`display: contents`), is the bar then: the events on a strip, and under it the page's one and only Play row. So whatever is
  added to `#transport` is there as well; nothing is copied or moved. The strip is drawn only while it can be seen (`drawStrip`,
  `placeStrip`). The page behind is held at its size (`holdPage`) until the window has its old one back, so it is as it was in the very
  first picture (in Voidrec's real window the size changes in the same frame as the full screen ends, or one frame later). C, I and O show
  the range on the strip, and a message says so with a button to the clip panel, which is in the window. **Edge takes no click for
  anything outside the full-screen element, only for a dialog** - a message was in front of the picture, but a click on it went to the
  video - so `#toast` is moved into `#vidcol` meanwhile. Esc is Edge's own there: the page never gets the key, also while a popup is open
  (so the popup on top is closed when the full screen ends, as Esc would do in the window; `navigator.keyboard.lock` might get the key,
  not tried).
  For tests: without a window Edge keeps its size in full screen (so does a real one with Playwright attached), and it refuses a page that
  has lost the focus (one Tab too many).
- **The clips made from a game** (Dec 2026): gold marks at the bottom edge of the ruler, and their number in the History row. Both come from
  `clipsCache` (the Clips list; nothing more is asked) whenever `loadClips` has run. The number is written into the rows afterwards
  (`countClips`), not made with them: a new clip must not make the History list anew. `drawClips(el, from, to)` fills any strip,
  `clipAt` is the mark at the mouse, `clipTip` what the box says. At least 12px wide, each beginning at least 14px after the one before it: of
  clips of the very same moment (one *Balanced*, one *Fit under 10 MB*) each has its own mark, side by side, instead of one mark for
  several, whose click could only open one of them. On the ruler a click just above a mark counts as on it, higher up it jumps; pressed and dragged,
  a mark scrubs. So that gold is not taken for gold: the marks are dim while a clip is being made (between its handles one looked like a part of
  them; at the handles the mouse has the handles), and "Only the action"'s gold playhead has a dark gap where it crosses one. In full screen
  they are above the strip (`#stripClips`), clear of its playhead. A click there opens the clip's window over the full screen, and closing it
  leaves everything as it was; a clip's own full screen then lies on top of the game's (`inFull` stays true, and nothing is taken down).
  Checked 2026-12-31 in a real Edge window filling a 2560x1440 screen, with real input: click, Close, Esc. A double click opened a clip and closed it
  again (its second half was a click beside the popup), also in the Clips list: `closeOnBackdrop` now takes no second click.
- **Playback speed** (Dec 2026; the owner's own idea instead of a list or four buttons: a slider with "a stronger attraction" at 1x). `SPEED`
  and `speedControl(box, video)` in app.js; every player row gets one with that call, and `setSpeed` sets all of them: one speed for the viewer, not
  saved. Always `defaultPlaybackRate` as well: a new `src` goes back to that. How it looks is the owner's own (2026-12-31, after seeing it in every
  situation): no word "Speed", the value as plain text with an ordinary "x" (never the multiplication sign, also in the guide and tooltips), a short slider
  (80px, the volume has 120) at the right end of the row, and **1x exactly in the middle**, although 0.25x is four times slower and 2x only
  twice as fast; each half is even. The value is gold at another speed, a click on it goes back to 1x. The pull at 1x (14 of 62 px, the steps beside it have
  1 to 2 each) is taken off the two halves (`speedAt`, `speedPlace`), so 0.95x and 1.05x can still be
  had by dragging; a plain "near 1x = 1x" would have swallowed them. The knob is not round and the filled part starts at 1x, so that it is
  not taken for the volume. Measured in Edge: the sound is there from 0.25x to 2x, as high and loud as at 1x, also while the slider is
  dragged; and at 2x at most one picture past the end of a part or a clip's preview is shown, as at 1x (it is 33 ms of the game then).
- The Play row in a narrow window (`fitPlayer`, `GIVES`): the speed's slider folds up (under 585px; a click on the value shows it above the
  row), "Only the action" gives up its words, then the volume gets shorter, then Play gives up its word and the gaps go from 8 to 6px, and
  under 240px the speed's value goes as well - at another speed than 1x the volume goes instead, whose place and width it then has. So the
  row's narrowest width (`vidLo`, 197px) is what it was before all these (a different one moves every point where something steps
  aside). `test_small.py` narrows it a pixel at a time. It goes by the spacer: that has a width only when
  nothing else in the row wants more. Something new in the row must grow like the volume (`flex-grow` 1000), or have a fixed width.
- The page's frame loop (`tick` in app.js: playhead, highlighted event, clock) runs at every frame only while the video plays,
  seeks or is dragged, else every 250 ms; `wake()` starts frames. (At every frame always, the window cost ~1.5% of a core just
  being on screen.) The History list is rebuilt only when its rows changed (rebuilt every 10 s, it ate clicks).
- **History by day, and the search box** (Dec 2026, the owner's choices). A day is the calendar date a game started on, midnight to
  midnight in local time - not "the evening before" for a game after midnight, which was offered. What is zero is left out of "2 won · 4
  lost", so a day of only games without a result says nothing. The rows have no date of their own. The day's heading stays at the top
  (`--day-h`), the list's fade begins under it.
  The box (`#find`) is one for both tabs, and a filter: no ranking, the list keeps its order. `search()` in app.js is all of the
  matching, pure (`searchable()` = what a game or clip can be found by); `test_history.py` has a table of what each word must find,
  and all champions' names. A word fits what *starts* with it, never the middle; only my own champion counts. Where a word can mean
  several things the likeliest wins (champion of just that name > start of a champion's > a whole other word > the start of one): "ma"
  would otherwise show every game, because of Mayhem. The one slip that is allowed (4+ letters, only when nothing fits) is kept
  strict: looser, and a name written right, of a champion never played, brought up another one (Lee Sin for "sion").
  Rows that do not fit are `hidden`, not taken away: nothing is made anew while typing, and the column's smallest width, measured
  with them (`.panel.measure`), does not change. A game that was just saved and would be hidden clears the search.
- The window behaves like an app: `app.js` blocks the browser's right-click menu, shortcuts (except copy/paste/select/undo, zoom,
  F5), dragging (except clips) and drops; `winsys.prepare_window_profile` turns off Edge's selection pop-up in the window's profile.
- The viewer has no native video controls (own Play/Mute/volume), for a clip neither. Volume never affects exports. What switches on and off with
  a key (Space, A, F, M) does so once, however long the key is held.
- **Shortcuts go by `keyOf(e)`, never `e.key`** (Dec 2026; the owner types Greek too): with another alphabet switched on the key with M on it
  types a μ, also with Ctrl, so none of the letters worked, and `browserShortcut` took Ctrl+C, V, X, A and Z for keys to block. Where a letter of
  ours is typed, that counts (French: A is where A is printed), else the key's place. `test_keys.py` presses every key in both
  languages; seen with real Greek key messages in a real Edge window on the hidden desktop (2026-12-31).
- A message (`toast`) is there for 3.5 s; one with a button or about a problem 7 s, with an x to close it (it was 12 s with a button, and no x, until
  Dec 2026). It stays in the corner, also over Create clip: above the clip panel it cut across the timeline's box, and the owner found that
  ugly (2026-12-31).
- The shortcuts are not on screen: the keyboard button at the right of the player controls (or `?`) opens `#dlgKeys`.
- The New clip panel: Enter in *Name* is a click on Create clip (one press, one clip; the focus then goes back to the player); in Start,
  End and the custom size it only takes what was typed. Esc does nothing there on purpose: the panel is no pop-up (the player and
  the timeline are used beside it), and Esc would throw away the edges.
- **A popup opens with `openPopup(dlg)`**, never `showModal()` alone: that puts the focus on the first button, so Space closed Settings
  and renamed a clip instead of playing it (`<dialog autofocus>` is no help, Edge 159 ignores it). The exceptions: "are you sure?" starts
  on Cancel, so that no stray key deletes, and Licenses on its list, so that the keys scroll it. `openClip(c)` shows a clip from anywhere.
- **The clip window** (`#dlgClip`, Dec 2026; the owner's pick: the same pop-up, as big as the window allows, with a player like the game's). `openClip`
  asks `/api/clips/<id>` first (`clip_info` in clips.py: the record, the picture size and fps - looked up once for older clips -, the events of its
  game that are in it), so everything is in its final place in the first picture. That question is also what says that a clip is gone, that its
  folder is, or that the folders are being moved (`clipFailed`); so it takes as long as the clips' drive needs to wake up, as for a game.
  Its size is CSS alone: 185px of its height are not the picture; when a part of it gets another height, change that number (`test_clipwindow.py`
  notices). Its times are the clip's own seconds (`dc.marks`). A click on an event goes where it was clicked, not 3 s before it: in ten
  seconds that would be somewhere else. The strip, the full screen, the row that gives way, the volume and the speed are the same code as the
  game's: `GAME` and `CLIP` are the two players, `gameStrip` and `clipStrip` their strips. There are no browser controls any more, and nothing of
  what they needed. `letClipGo` lets go of the file for a rename or a delete and keeps the picture meanwhile. While it is open, messages (`#toast`)
  are put into it: outside an open popup nothing can be clicked, a click on *Copy file* in a message went to what was behind it. The second
  click of a double click on a row or a mark lands in it (`clipNew`) and does nothing there. Edge's own Esc was tried with real keys in a real
  Edge window (2026-12-31): from the clip's full screen it leads back to the clip window, also when a game's full screen lies under it.
- Row actions (Delete, Copy file on game/clip rows) are 24px icon-only buttons (`iconBtn` in app.js, bin/copy symbols in
  index.html) with the name as tooltip; header and dialog buttons keep their words.
- Buttons (owner's choices): two heights, 28px and 24px (`.sm`); every label sits in `<span class="t">` (app.js `label()`) so
  capitals are centred at every zoom (`tests/test_buttons.py` measures pixels). Measure zoom only with a really zoomed Edge
  (`--force-device-scale-factor`, same pixels as Ctrl +); Playwright's `device_scale_factor` places text differently and has
  passed buttons that were a pixel off. No hover on filter toggles or History/Clips
  tabs, no pressed look; disabled buttons never react to hover; Delete turns red only on hover, except in the confirm box.
- Spacing and wording (keep new UI to these; `test_layout.py` checks several): 16px margin around the main area, and the
  sidebar footer's bottom lines up with it; 8px between parts and between action buttons (6px inside a cluster: filters, zoom,
  field + Browse); boxes (timeline, Events, clip panel) 10px inside; sidebar rows 12px at the sides, their hover buttons ending
  where the text does; dialogs 14px, every title bar 45px with words only (no icons); selected row = 3px gold bar; small controls have 3px corners, boxes
  none. Text: parts of a line are joined with " · ", dates to the minute, "events" (not "markers"). Controls with nothing to act
  on are greyed out (no video: the player; no game: zoom, and the filters are not shown).
- Layout of the main area: a top part with the video (Play/Mute row under it) on the left and Events as a tall column on the
  right; below it, across the whole width, the Show filters, the timeline and the clip panel. Left column and Events column are
  resizable (widths in the viewer's prefs, one Events width for the whole app); both minimums are *measured* (the left column from
  its widest row; Events from a stand-in row: square, time, icons, the start of the text, a whole Clip button - `measureEv` in
  app.js); the video takes what is left of the width (never under 320px while Events can give way) and the top part what is left
  of the height; the window must never show a scrollbar. In a narrow window the left column (`sideMax`) and the volume slider
  give way so that video and Events still fit side by side. A row's text runs to the right edge and only there is cut with "..." (full text = tooltip); the Clip button (on hover / the highlighted row) floats over the end of the text, and there is always room for all of it.
  The three scrolling lists (History, Clips, Events) fade at an edge with more rows beyond it (`.fades`, `updateFades`).
  No multikill number in the Events list (the text says it); the timeline markers have it. Zoomed out, the number's box (14px) is
  wider than the multikill: it grows to the left where it would reach the next kill (`renderLanes`), and lies above single kills.
  Events is a framed box like the timeline's (panel colour, border, heading inside) whose edges line up with the video's top,
  the Play row's bottom and the timeline's right edge (`test_layout.py` checks it, and how many rows show). Its starting width
  fits a one-victim row; a Penta Kill row may end in "..." there - the owner's choice (Dec 2026), keep it.
  Tall windows (the owner has a 1440x2560 portrait screen; narrow windows): `pickLayout` in app.js puts Events under the timeline
  instead (`#main.below`: `#top` and `#vidcol` become `display: contents`, CSS `order`), the video exactly as tall as its picture
  (`--ar` = the video's shape) and Events take the rest (at least 6 rows, no handle; fewer, down to 1, before the video gets
  under 150px). There the clip panel takes its room from Events, so nothing above it moves; with no room for one row Events step
  aside (`.noev`) until it is closed. No part may ever lie over another, at any window size: give no flexible part a smallest
  height that its container does not know of (Dec 2026: the filters covered the Play row; `test_small.py`).
  It picks whichever way the video is bigger (beside wins up to 10%), from the window, left column, timeline and video shape
  only - never the dragged Events width or the clip panel, so the list does not jump while the user does something.
- **Small windows** (Dec 2026; until then Events were cut off at the window's edge, with their Clip buttons, wherever the three did
  not fit side by side: under 771px with the tests' library, about 860 with the owner's). Both columns give way down to their
  measured minimums; what does not fit then steps aside *as a whole*, nothing is made narrower or cut off. First the left column
  (`fitSide`, `.noside`): when there is no room for Events beside it - neither beside the video (Play row + handle + `evLo`: 446px of
  main area) nor, in a window at least 570px high, under the timeline - or less than `mainLo` (240px: the header's buttons and the
  start of the title). A button at the left of the header (`#btnSide`, only then) shows it over the main area, until a game is
  chosen, a click beside it or Esc (`showSide`): History, Clips and Settings must be reachable at every size. Then Events (`place`
  "none"): under 478px wide and 570px high. So everything fits from 312x400 up; in a lower window the timeline's bottom is cut off
  (while the clip panel is open, the header). With room again both are as wide as they were: a handle that cannot move remembers
  nothing (`keepW`). Nothing flickers: every switch has some slack (`SPARE`), and none may depend on where a line wraps (`tall` and
  the comparison count with fixed heights; the clock is cut off instead of wrapping). `test_small.py` pulls the window's edge over
  every switch point, `test_buttons.py` does it in a really zoomed Edge.
- Event rows always read: killer icon, arrow, victim icon(s), then text ("You killed Ahri", "Zed killed you", "Kai'Sa: Penta Kill").
- Removed on purpose (do not bring back unasked): Keep, Moments tab, "multikills at least" filter, Download/Drag buttons,
  the old Settings "Recording" options (always records from the loading screen; always records every game mode; today's section
  of that name is only smoothness and picture quality),
  recorder.bat / viewer.bat / setup.bat (replaced by Start Voidrec.bat and the automatic package install), OBS and
  every OBS setting (replaced by `voidrec/capture.py`; config-only: `video_height`, `video_bitrate_mbps`, `record_audio`),
  a "Pause recording" option (the whole game is always recorded so the timeline stays game time + offset), and any
  fallback capture of the whole monitor (a recording failure must be found and fixed, not hidden).
- Packaging goal: a single small portable `voidrec.exe` with Python bundled (File Pilot is the size/simplicity example), a
  minimal installer later; see `PLAN-native-app.md`.
- The recorder looks for League's processes every 2 s (0.5 s while the client is open): a scan costs ~5 ms CPU, and the app
  runs all day. Never pop up windows during a game (message boxes only after the user acts, or for repeated crashes).
- **Never make a ctypes class (`Structure`...) inside a function that runs again and again**: ctypes keeps every `WINFUNCTYPE` it
  was ever asked for, with the classes in it, until the program ends. `WindowIcon` made two at each question about Voidrec's
  window: 30 KB a look, 100 MB an hour for as long as the window was open, in every release up to v0.74 (found 2026-12-25; the
  owner's stood at 1.5 GB after half a day; `test_window.py` looks 600 times). Measured with it: nothing else grows - the process
  scan, asking the game's API, the page's requests and event stream, recorded games, opening the sound capture anew (2 handles
  each, but no memory). The app takes ~45 MB, plus ~0.3 MB for each game in the library (`storage._cache`).
- Settings > Viewer shows times in **ms**; config.json still stores seconds (`seek_lead_seconds`, `clip_*_seconds`).

## Testing - do this for every change, before saying it is done
Everything runs on the owner's **Windows 10 PC** (not a Linux sandbox). Always use `py`, the Python that `Start Voidrec.bat`
starts (3.15 here); plain `python` on this PC is a different install (Microsoft Store 3.13).
One-time setup: `py -m pip install -r requirements.txt -r requirements-dev.txt` then `py -m playwright install chromium`.

    py tests/run_all.py            # everything, ~45 s and ~130 processor-seconds - REQUIRED before a change counts as done
    py tests/run_all.py --changed  # only what your change can have broken: while working
    py tests/run_all.py ui layout  # just some (see --list)
    py tests/run_all.py --fresh    # really everything, also the two heavy suites below even if nothing they depend on changed

**A change is not done until a full run has passed** (the owner's rule, Dec 2026). `--changed` and named suites are quick
looks while working: the skipping can miss things (the `package` rule is hand-written; a Windows, Edge or GPU driver update
reruns nothing; a suite that only sometimes fails stays "passed").
**A normal run reuses two suites** (`reuse=True` in `SUITES`): `buttons` (~70 processor-seconds: real Edge, every button measured in
pixels at five zoom steps) and `package` (~25: builds the exe), when everything they depend on is as it was when they last passed
- the viewer's files and the library for `buttons`, `exe_inputs()` for `package`, plus the versions of Python, the packages,
Windows (build), Edge and the graphics driver (`environment()`). Both are then said to be "not run again". `--fresh` runs them.
**What `--changed` leaves out**: a suite whose files have not changed since it last passed. Which files it used is noted
while it runs
(`tests/trace/sitecustomize.py` -> `tests/.work/passed.json`), so there is no list to maintain; browser suites depend on the
viewer's files and on what is *in* the fake library, `package` (builds and runs the exe) on its own rule (`exe_inputs` in
`run_all.py`: startup/ffmpeg/recorder files and import lines, not the page or the library code).
Suites run side by side, each suite (or part of one, `SUITES` in `run_all.py`) in its own "slot": a throw-away copy of the
app in `tests/.work/proj<N>` with its own viewer and port (`VOIDREC_TEST_SLOT`, see `tests/common.py`). The browser suites' fake
games are made in a second by `tests/fixture.py` (the real `Session` and storage code on a fast clock, plus a test video);
recording for real from the loading screen is `test_loading.py`. Because that video is a stand-in, two checks play what the
recorder itself makes (keep them): `test_capture.py` in Edge (the real graphics-card encoder) and `test_app2.py` in the viewer
page (a recording the app just saved). A fake Data Dragon serves icons. A passing suite prints one line, a failing one
everything it printed (also `tests/.work/logs`; `-v` prints all).
**Keep it cheap** (measured in processor-seconds of everything the suites start, not in seconds on the clock - a Windows job object
adds that up exactly; the PC's own busy-ness, Defender scanning the files the tests create and so on are not in it). The runner starts the
next suite only while the whole PC is under what it does without us plus a third (never pinned, the PC stays usable). Running more
at once is no help and no priority tricks are used: **a test that fails because the PC is busy is a wrong test** (it asserts how
fast the PC is) - fix it so it waits for the thing, never give it more of the PC. Where the processor goes: starting programs
(Chromium ~3, Playwright's node ~1, the viewer ~1, per browser suite), real recordings, `buttons`' Edge. ffmpeg is the usual
suspect: measure a change to how the fake picture is made with `psutil` on the ffmpeg process (a "fix" once made it 50 times dearer):
- Never wait a fixed time where you can wait for the thing. In the viewer: `tests/web.py` (`watch(page)` before `goto`,
  `settle(page)` after doing something, `until(page, js)` for one condition); elsewhere poll for the condition.
- A fake game costs real seconds: make it only as long as the check needs.
- A long suite: cut it into parts (the script gets the part's name as argument).
- Never read every process's command line in a loop (psutil: about 1 s each time), and use a short connect time-out when
  asking whether something is up (Windows takes 2 s to refuse a connection).
- A suite with a fake League listens on its own port; the test config points at one where nothing listens.
- A fake game ends when the recorder has been *shown* its end, not at a fixed time (`common.Ending`): a game that closes
  one second after GameEnd fails whenever the recorder was a second late, which says nothing about Voidrec. A game starts when
  the recorder first asks about it (`test_package.py`) or once the first picture exists (`test_loading.py`, `test_session.py`).
- Every wait is for the thing, with a generous limit (nothing is lost by it when the thing happens): `until()` defaults to 20 s,
  a first picture 90 s. A speed limit in a check is only for telling "quick" from "waited out a 20 s / 60 s time-out".
- Judge a recorder against what the test itself managed (the test window's own redraw rate in `test_capture.py`), not against a
  number that only holds on an idle PC.
- A test only ever ends processes it can show are its own (`apphelp.ours`): Windows reuses an ended program's number at
  once, so a number from a log can be anybody's program by now. `psutil.process_iter` remembers every process by its number and
  goes on naming the old program (measured 2026-12-30: after 1 s): `cache_clear()` before looking for something to end.
**Screenshots land in `tests/.work/shots` - open the relevant ones (Read tool) and look at them** after any visual change; a green
test does not prove it looks right. When you fix or add something: add a check to the matching `tests/test_*.py` (or a new suite
in `SUITES` in `run_all.py`; cut a suite that grows much past ~10 s into parts), reproduce the bug first when you can. Use `BASE` / `PROJ`
from `common.py`, never a fixed port or path (`UNWRITABLE` is a folder that cannot be made, `NO_DRIVE` one whose drive is not there). Do not run two copies at once (viewers on ports 29901 and up, mocks 29990-29996;
run_all refuses to start if one is busy). A test script run by hand (`py tests/test_x.py`) uses slot 0: `tests/.work/proj`, port 8799.
The owner's real Voidrec may be running (port 8765) while you test; it restarts itself when you edit files - that is fine.
Never start the real app from a test copy or a worktree without the test variables below (it would point the Windows
start-up entry at that copy, and its config/cache/log would land in the real `%LOCALAPPDATA%\voidrec`): `common.py` sets `VOIDREC_DATA` (= the slot's throw-away copy), `VOIDREC_TEST_DESKTOP_LOG` (desktop actions ->
a log file, no tray) and `VOIDREC_TEST_NO_PROC` (never look at the real League processes) and `VOIDREC_TEST_CAPTURE=fake` (the recorder films a generated
picture, never this PC's screen) for everything tests start. Two suites open small real windows for a few seconds on purpose:
`capture` (films plain Win32 test windows with the real encoder and checks the video clock with a white flash; also plays two
-60 dB tones (inaudible) for ~2 s - one from the test process = "the game", one from an unrelated process - and checks that only the
first is recorded, in step with the picture) and `window` (Voidrec's app window and Windows' folder window).
**Test windows must never get in the owner's way** (they type while tests run): `window` opens its windows on a desktop of its own
that is never shown (`tests/hidden_desktop.py`); `capture` must film on the real screen (WGC does not draw other desktops), so its
windows open at the bottom of the stack without activation - not Tk (it always takes the keyboard), not WS_EX_TOOLWINDOW or
WS_EX_NOACTIVATE (WGC refuses those). Muting a test sound in the mixer mutes it for the recorder too (and Windows remembers
python.exe's volume: never call `waveOutSetVolume` in a test).
Tests must never touch the owner's real desktop or data: no paths outside `tests/.work` (on Windows `/proc/x` is just `C:\proc\x`),
no recording of the real screen or game, and "Show in folder" / "Copy file" only write to `tests/.work/desktop<N>.log`
while `VOIDREC_TEST_DESKTOP_LOG` is set (run_all sets it for each test viewer).

Things the automated tests can NOT prove (check by hand): filming the real League window (the `capture` suite films a test
window; League's own window could behave differently, e.g. exclusive fullscreen), League's real sound (process loopback of the real game; the test uses a stand-in process), loudness, AMD/Intel encoders (only NVENC
is on this PC), the real League process/API, Show in folder (Explorer; Copy file is
tried for real on a clipboard of its own, `tests/own_clipboard.py`), real champion icons from Riot, audio loudness, the
tray icon/menu/notifications (a click on a notification, where it pops up or later in the panel: `py tests/check_notification.py`,
by hand, plays the user with the real mouse in every situation), the real Start-menu entry and start-up entry, how the app window looks on the taskbar.

## Conventions
- Python 3, minimal dependencies (requests, flask, psutil, imageio-ffmpeg). `.bat` files use CRLF.
- Keep `web/app.js` dependency-free; check syntax with `node --check web/app.js` after editing.
- Don't add features the owner did not ask for; ask or note ideas at the end of a reply instead.
- Release: `voidrec.exe` through the Release workflow (see `voidrec/update.py` above); the source can be zipped without
  `tests/.work/`, `__pycache__`, `.git`.
