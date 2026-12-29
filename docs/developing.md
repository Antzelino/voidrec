# Developing Voidrec

Voidrec is one background process: a recorder thread, a small Flask server for the viewer, and a tray icon. The viewer is plain
HTML/CSS/JS in `web/` with no build step. Recording and clips use ffmpeg (bundled through `imageio-ffmpeg`, or our own slim build).
`CLAUDE.md` holds the detailed project notes (written for Claude Code, but useful to anyone).

## Running from source

Install Python 3.10+, then double-click `Start Voidrec.bat`: it installs `requirements.txt` when it changes and starts the app.
Code changes need no restart by hand: the running Voidrec restarts itself a few seconds after its Python files change (once no
game is being recorded), and `web/` is served fresh, so press F5 in the viewer.

To work on one part alone:
- `py viewer.py`: only the viewer, on the port in `config.json` (quit Voidrec first; it uses the same data folder).
- `py recorder.py --no-video`: only the recorder, in a console, without video.

Voidrec's data folder is `%LOCALAPPDATA%\voidrec` (the env variable `VOIDREC_DATA` moves it).

## Where things are

| Path | What |
| --- | --- |
| `app.pyw`, `voidrec/launcher.py` | Start-up: one copy only, package install, supervises and restarts the app |
| `voidrec/app.py` | The app process: recorder + server + tray |
| `voidrec/watcher.py`, `voidrec/session.py` | Notice a game, record it, save it |
| `voidrec/capture.py`, `voidrec/procaudio.py`, `voidrec/soundfix.py`, `voidrec/livejoin.py` | Window capture (ffmpeg), the game's own sound, smoothing over gaps in it, joining picture and sound while the game is on |
| `voidrec/analyzers.py` | Game events -> timeline markers |
| `voidrec/storage.py`, `voidrec/move.py`, `voidrec/clips.py` | Library, clean-up, moving folders, clip export |
| `voidrec/server.py`, `web/` | The viewer |
| `voidrec/tray.py`, `voidrec/notifications.py` | The tray icon; Windows' notifications and what a click on one does |
| `voidrec/config.py` | Defaults for every setting |
| `build.py`, `tools/ffmpeg-build/` | The portable exe, and the slim ffmpeg inside it |
| `voidrec/update.py`, `.github/` | voidrec.exe updating itself, and the workflow that makes releases |
| `tests/` | Automated checks |

## Adding a marker type

Everything on the timeline comes from **analyzers** in `voidrec/analyzers.py`. An analyzer reads the recorded game
(`game["events"]`, `game["players"]`, `game["me"]`) and returns markers:

```python
@analyzer
def first_blood(game, cfg):
    return [{"id": f"fb-{e['EventID']}", "t": e["EventTime"], "type": "first_blood", "label": "First Blood"}
            for e in game["events"] if e.get("EventName") == "FirstBlood"]
```

Raise `ANALYSIS_VERSION` in the same file and Voidrec re-analyzes every recorded game on its next start (the raw events are kept
for every game). The viewer adds a filter toggle for any new marker `type` by itself; give it a colour in `TYPE_META` in
`web/app.js`. A multikill is a `kill` marker (`kill_other` for somebody else's) that stands for all of its kills: `tEnd` is when the
last one was, and `tier` how many they are.

Game modes come with internal code names (ARAM Mayhem is `KIWI`, Arena is `CHERRY`); `GAME_MODES` in `voidrec/names.py`
translates them. A mode not on the list shows its code until a line is added there.

## Recording quality

**Settings > Recording** offers 30 or 50 fps and three picture qualities. The names, the numbers behind them, the bitrate limit
and the sizes shown under the choices are all in `voidrec/quality.py`. `config.json` keeps plain numbers (it only lists what
differs from the defaults in `voidrec/config.py`), and you can write others there: Settings then shows it as a choice of its own
and leaves it alone until you choose something else. The rest is not in Settings:

| Setting | Default | |
| --- | --- | --- |
| `video_fps` | 50 | In Settings: 30 or 50. 50 makes files about 1.4× as big as 30, 60 about 1.55× |
| `video_quality` | 36 | In Settings: *Smaller files* (48), *Normal* (36), *Sharp* (25). Lower = better picture, bigger files (5 lower is about 1.7× as big) |
| `video_bitrate_mbps` | 0 | The most a busy moment may use at 1080p (more for a bigger picture). 0 = follows the two above (7.4 at 50 fps and quality 36, 23.8 at quality 25). A number of your own always wins |
| `video_height` | 0 | Records a taller game window smaller (e.g. 1080); never enlarges |
| `record_audio` | true | false = no sound |
| `post_game_max_seconds` | 180 | Longest time to keep recording on the end screen |
| `sync_adjust_seconds` | 0 | Moves the markers if they are always early or late |

NVIDIA and the processor encode at a constant quality, with the bitrate limit on top. AMD and Intel are given a bitrate to aim
for (60% of the limit), so there the choices work through the limit, and a `video_bitrate_mbps` of your own replaces the choice
of quality. When no graphics card can record, the processor does it, at 30 fps at most. `cache/last_encoder.txt` says what
recorded the last game; Settings goes by it.

## Tests

Once: `py -m pip install -r requirements.txt -r requirements-dev.txt`, then `py -m playwright install chromium`.

```
py tests/run_all.py             # everything, about 45 s
py tests/run_all.py --changed   # only what your changes can have broken
py tests/run_all.py ui layout   # some suites (see --list)
py tests/run_all.py --fresh     # also the two heavy suites when nothing they depend on changed
```

Use `py` (the Python `Start Voidrec.bat` uses). The tests drive the viewer in a headless browser and work on throw-away copies in
`tests/.work`, never your real games or settings. They don't open Explorer or your browser, touch your clipboard, show
notifications, change Windows start-up, or film your screen, except two suites that open small windows of their own for a few
seconds (to test the recorder for real, and Voidrec's window).

`py tests/check_notification.py` is run by hand, because it takes over the mouse for about a minute: it shows real
notifications, clicks them where they pop up and later in Windows' notification panel, and checks that Voidrec comes to the
front with the keyboard and on the right game, whether its window was behind others, minimised, maximised or closed, or Voidrec
was not running at all. Run it after changing `voidrec/notifications.py`, or `_bring_to_front` in `voidrec/winsys.py`.

## Installing

`voidrec/install.py`: the exe is its own installer (per user: `%LOCALAPPDATA%\Programs\Voidrec\voidrec.exe`, Start menu /
desktop `Voidrec.lnk` made through PowerShell, an `HKCU` Uninstall entry that runs `voidrec.exe --uninstall`, the existing Run
key for start-up; `voidrec/notifications.py` writes its own two entries, for every running copy). The welcome card and Settings button are `#dlgInstall` in `web/`; the server side is `/api/install`
(`GET` state, `POST` install, `/decline`) and `/api/quit` (the uninstaller asks a running Voidrec to close). Installing copies
the exe, then ~1 s later starts the installed copy with `--supervise --open --handover` and quits itself. `test_install.py`
runs it all with `VOIDREC_INSTALL_DIR`, `VOIDREC_TEST_INSTALLABLE` and `VOIDREC_TEST_EXE`; only the file copy is real.

## Building the exe

`py build.py` (what `Build Voidrec.bat` runs) builds `dist/voidrec.exe` with PyInstaller (installed from `requirements-build.txt`
the first time). It puts our slim ffmpeg inside when `tools/ffmpeg-build` has built it (19 MB exe), otherwise the standard one
(53 MB); `--ffmpeg PATH` picks another. The `package` test suite builds the exe and runs it alone in an empty folder.

## Updates

`voidrec/update.py` (used by the app and the launcher; standard library only). Only voidrec.exe updates itself. It reads
`releases/latest/download/latest.json` (`{"version": "0.N", "size": ..., "sha256": ...}`), compares N, and on a click
downloads `releases/download/v0.N/voidrec.exe` as `voidrec.new.exe` beside the running exe, checks size and SHA-256, runs it
with `--selfcheck` (imports, `web/`, ffmpeg; a temporary data folder) and exits with code 77. The launcher, still holding its
lock, renames the running exe to `voidrec.exe.old` and the new one into its place, and starts it. Everything it needs is
imported before the first rename: a one-file exe cannot import after its file has moved. `cache/update/swapped.json` marks the
new version as on probation: after 5 minutes of running, the old exe is deleted; after 3 crashes before that, it is put back.
`test_update.py` runs all of it from source against a stand-in Releases page; `test_package.py` does it with real exes. The
`VOIDREC_TEST_*` variables for this are listed at the top of `update.py`.

## Releasing

A release is made only when you ask for it: GitHub builds `voidrec.exe`, tests it and leaves a **draft**; nobody sees it and
no Voidrec offers it until you press *Publish*. Turn on two-factor sign-in for your GitHub account
(your picture > **Settings** > **Password and authentication** > **Enable two-factor authentication**): whoever gets into the
account can send a program to everyone who uses Voidrec.

A voidrec.exe from before it could update itself never offers an update: replace it once by hand (quit it, open the new
`voidrec.exe`, **Settings** > **Startup** > **Install Voidrec...**). That includes the copy installed on your PC.

### Once: give GitHub the slim ffmpeg

GitHub does not build ffmpeg; it takes the one tested on your PC. FFmpeg with x264 is GPL software, so its source code goes
with it. Do this after the files below `.github/` have been pushed.

1. Collect three files:
   - `ffmpeg.exe`: already on your PC, `C:\Users\j-one\voidrec\build\ffmpeg\ffmpeg.exe`.
   - `ffmpeg-9.0.2.tar.xz` (FFmpeg's source): already on your PC, in the same folder.
   - `mingw-w64-x264-0.165.r3222.b35605a-3.src.tar.zst` (x264's source, about 8 MB): download it in your browser from
     <https://repo.msys2.org/mingw/sources/mingw-w64-x264-0.165.r3222.b35605a-3.src.tar.zst>.
2. On <https://github.com/Antzelino/voidrec> click **Releases** (right side of the page), then **Draft a new release**
   (or **Create a new release**).
3. **Choose a tag**: type `ffmpeg-9.0.2` and click **Create new tag: ffmpeg-9.0.2 on publish**.
4. **Release title**: `ffmpeg for voidrec.exe`. In the description, write:
   `FFmpeg 9.0.2 with x264, as inside voidrec.exe (GPL). Sources attached; our change and the build script are in tools/ffmpeg-build.`
5. Drag the three files onto **Attach binaries by dropping them here**, and wait until all have uploaded.
6. Tick **Set as a pre-release** (important: then it is never taken for a Voidrec version), and click **Publish release**.

### Each release

1. Commit and push everything you want in it (to `main`), or ask Claude to.
2. On GitHub: **Actions** tab > **Release** (left) > **Run workflow** > branch `main` > **Run workflow**. Wait for the green
   tick (some minutes).
3. **Releases**: the top entry says **Draft**. Download its `voidrec.exe`, quit your Voidrec, and try it (Windows may warn
   about an unsigned program: *More info* > *Run anyway*). A game with it is the best test.
   Afterwards quit it (tray icon > **Quit**) and start your usual Voidrec again.
4. On the draft click the pencil (**Edit**), add a few words on what is new if you like, keep **Set as the latest release**
   ticked, and click **Publish release**. Installed copies offer it within a day (or right after they are restarted).

Not happy with a draft: delete it, fix, commit, run again. Do not delete or replace the files of a published release; make a
new one instead. A red cross under **Actions**: click it to read which step failed.

### When ffmpeg changes

After rebuilding the slim ffmpeg (`tools/ffmpeg-build`), make a new pre-release with a new tag (for example `ffmpeg-9.0.2-2`),
with the sources of what is in it, and put the tag and the file's SHA-256 (PowerShell: `Get-FileHash build\ffmpeg\ffmpeg.exe`)
into `.github/ffmpeg-release.json`. A new FFmpeg version also goes into `THIRD-PARTY.txt` (its heading and text). After updating Python packages on this PC, update `.github/constraints.txt`.
Their licenses (**Settings** > **Licenses**) follow by themselves; the build stops if a new package's license would be missing.
After moving to a new Python version, check `THIRD-PARTY-PYTHON.txt` against Python's `LICENSE.txt` and its documentation page
"History and License".

## Security

The viewer listens on 127.0.0.1 only, answers only requests addressed to localhost, and anything that changes data needs a
special header and a matching origin, so a website cannot delete your games.
