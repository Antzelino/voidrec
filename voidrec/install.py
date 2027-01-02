"""Installing Voidrec - and taking it off the PC again.

There is no separate setup program: the packaged `voidrec.exe` is its own installer. Run from anywhere, it just works
(portable); "Install" (the welcome card the first time, or Settings > Startup) puts a copy in a standard place and makes the
shortcuts the user picked. Per user, no administrator rights:

    %LOCALAPPDATA%\\Programs\\Voidrec\\voidrec.exe     the installed copy
    Start menu / Desktop                             Voidrec.lnk, only the ones that were ticked
    HKCU\\...\\Uninstall\\Voidrec                      the entry in Windows' "Apps & features" (runs `voidrec.exe --uninstall`)
    HKCU\\...\\Run\\voidrec                            "start with Windows" (the setting, kept by winsys.sync_autostart)
(and what every running copy writes for its notifications: notifications.py; what Windows makes when it is pinned: pins.py)

Never touched, installing or removing: the games and clips folders. Settings and library records (`config.DATA`) are only
deleted when the user says so while uninstalling.

Standard library only. Under the test runner every desktop action (shortcuts, registry, starting the installed copy,
deleting the original) is only written to the test desktop log (util.test_desktop); the file copy is real, into the folder
VOIDREC_INSTALL_DIR names. VOIDREC_TEST_INSTALLABLE=1 lets a non-packaged copy (the tests) offer installing; VOIDREC_TEST_EXE
names the file that stands in for voidrec.exe."""
from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from .config import DATA, FROZEN, update_config
from .util import log, test_desktop

NAME = "Voidrec"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Voidrec"
DECLINED = DATA / "cache" / "install.declined"      # "Keep running from here" was chosen: the card is not shown again
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
SHORTCUT_FOLDERS = {"startmenu": "Programs", "desktop": "Desktop"}     # -> .NET's names for the user's own folders

# set by the app: makes it quit (so the installed copy can take over, or the uninstaller can remove the files)
quit_hook = None


class InstallError(Exception):
    """Something the user can be told in plain words."""


# ------------------------------------------------------------------ where things are

def install_dir() -> Path:
    custom = os.environ.get("VOIDREC_INSTALL_DIR")
    if custom:
        return Path(custom)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / NAME


def installed_exe() -> Path:
    return install_dir() / "voidrec.exe"


def current_exe() -> Path:
    return Path(os.environ.get("VOIDREC_TEST_EXE") or sys.executable).resolve()


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def is_installed_copy() -> bool:
    """This is the installed voidrec.exe (not a portable one, not a checkout)."""
    return FROZEN and _same(Path(sys.executable), installed_exe())


def installable() -> bool:
    """This copy can be installed: a packaged voidrec.exe that is not the installed one already."""
    return (FROZEN or bool(os.environ.get("VOIDREC_TEST_INSTALLABLE"))) and not is_installed_copy()


def other_copy_installed() -> bool:
    """An installed copy exists and this is another one (a portable run beside it)."""
    return installed_exe().is_file() and not is_installed_copy()


def start_command() -> list:
    """What a button pinned to the taskbar starts: the installed copy if there is one, else this one."""
    from .winsys import launch_command
    return [str(installed_exe())] if other_copy_installed() else launch_command()


def offer() -> bool:
    """Show the welcome card: a copy that can be installed, with nothing installed yet, that has not said "not now"."""
    return installable() and not installed_exe().is_file() and not DECLINED.exists()


def state() -> dict:
    return {"installable": installable(), "installed": is_installed_copy(), "offer": offer(), "dir": str(install_dir()),
            "from": str(current_exe().parent), "otherInstalled": other_copy_installed()}


def decline() -> None:
    try:
        DECLINED.parent.mkdir(parents=True, exist_ok=True)
        DECLINED.write_text("")
    except OSError as e:
        log(f"Could not remember that installing was declined: {e}")


# ------------------------------------------------------------------ Windows pieces

def _powershell(script: str, **env) -> bool:
    """Run a PowerShell snippet (its values come in environment variables: no quoting trouble). True if it worked."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                           env={**os.environ, **env}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           creationflags=NOWIN, timeout=60, text=True, errors="replace")
    except (OSError, subprocess.SubprocessError) as e:
        log(f"PowerShell could not be run ({e}).")
        return False
    if r.returncode != 0:
        log(f"PowerShell failed ({r.returncode}): {r.stdout.strip()[:300]}")
    return r.returncode == 0


def make_shortcut(where: str, target: Path) -> None:
    """Voidrec.lnk in the user's Start menu or on their desktop (wherever Windows says those are, OneDrive or not)."""
    if test_desktop("shortcut", f"{where} -> {target}"):
        return
    folder = SHORTCUT_FOLDERS[where]
    ok = _powershell(
        f"$d=[Environment]::GetFolderPath('{folder}');$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Voidrec.lnk'));"
        "$s.TargetPath=$env:VR_TARGET;$s.WorkingDirectory=Split-Path $env:VR_TARGET;$s.IconLocation=$env:VR_TARGET+',0';"
        "$s.Description='Voidrec records your League of Legends games';$s.Save()", VR_TARGET=str(target))
    if not ok:
        raise InstallError(f"Could not make the {'Start menu' if where == 'startmenu' else 'desktop'} shortcut.")


def remove_shortcut(where: str, target: Path) -> None:
    """Delete Voidrec.lnk - only if it points at the installed program (not somebody's other file of that name)."""
    if test_desktop("shortcut-remove", f"{where} -> {target}"):
        return
    folder = SHORTCUT_FOLDERS[where]
    _powershell(
        f"$f=Join-Path ([Environment]::GetFolderPath('{folder}')) 'Voidrec.lnk';if(Test-Path $f){{"
        "$t=(New-Object -ComObject WScript.Shell).CreateShortcut($f).TargetPath;if($t -eq $env:VR_TARGET){Remove-Item $f -Force}}",
        VR_TARGET=str(target))


def _size_kb(path: Path) -> int:
    try:
        return path.stat().st_size // 1024
    except OSError:
        return 0


def write_uninstall_entry(exe: Path, installed_now: bool = True) -> None:
    """The entry in Windows' "Apps & features" (Settings > Apps) that removes Voidrec again."""
    from .version import version
    values = {"DisplayName": NAME, "DisplayVersion": version(), "Publisher": NAME, "InstallLocation": str(exe.parent),
              "DisplayIcon": str(exe), "UninstallString": subprocess.list2cmdline([str(exe), "--uninstall"])}
    what = "add" if installed_now else f"refresh {values['DisplayVersion']}"
    if test_desktop("uninstall-entry", f"{what} {values['UninstallString']}"):
        return
    if not sys.platform.startswith("win"):
        return
    import time
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if installed_now:
            values["InstallDate"] = time.strftime("%Y%m%d")
        for name, value in values.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, _size_kb(exe))


def refresh_uninstall_entry() -> None:
    """At the installed copy's start: the entry says the version and size of what is there now (after an update)."""
    try:
        write_uninstall_entry(installed_exe(), installed_now=False)
    except OSError as e:
        log(f"Could not refresh Voidrec's entry in Apps & features: {e}")


def remove_uninstall_entry() -> None:
    if test_desktop("uninstall-entry", "remove"):
        return
    if not sys.platform.startswith("win"):
        return
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    except OSError:
        pass


def _delete_later(path: Path, remove_dir: bool = False) -> None:
    """Delete a file that is in use right now (this program, or the downloaded copy that is still closing) once it is
    free: a little command that keeps trying for a minute. With remove_dir, the folder it was in goes too if it is empty."""
    p = str(path)
    if test_desktop("delete-later", p):
        return
    done = f'rmdir "{path.parent}" >nul 2>&1 & exit /b 0' if remove_dir else "exit /b 0"
    script = f'for /l %i in (1,1,60) do @(del /f /q "{p}" >nul 2>&1 & if not exist "{p}" ({done}) & ping -n 2 127.0.0.1 >nul)'
    try:
        subprocess.Popen(f'cmd /d /s /c "{script}"', creationflags=NOWIN | DETACHED, close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        log(f"Could not remove {path.name} afterwards: {e}")


# ------------------------------------------------------------------ installing

def perform(startup: bool, startmenu: bool, desktop: bool, delete_original: bool) -> None:
    """Copy this voidrec.exe to the install folder, make what was asked for, then (a second later, so the page gets its
    answer) hand over to the installed copy and close this one. Raises InstallError with a sentence for the user."""
    if not installable():
        raise InstallError("This copy of Voidrec cannot be installed.")
    src, dest = current_exe(), installed_exe()
    log(f"Installing Voidrec into {dest.parent} (start with Windows: {startup}, Start menu: {startmenu}, desktop: {desktop}).")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name("voidrec.exe.new")
        shutil.copy2(src, tmp)
        os.replace(tmp, dest)
    except OSError as e:
        log(f"Installing failed while copying: {e}")
        raise InstallError(f"Could not copy Voidrec to {dest.parent}: {e.strerror or e}")
    for want, where in ((startmenu, "startmenu"), (desktop, "desktop")):
        if want:
            make_shortcut(where, dest)
    try:
        write_uninstall_entry(dest)
    except OSError as e:
        log(f"Could not add Voidrec to Apps & features: {e}")     # not fatal: the shortcuts and the program are there
    update_config({"start_with_windows": startup})       # (the installed copy points the start-up entry at itself when it starts)
    DECLINED.unlink(missing_ok=True)
    threading.Timer(1.0, _hand_over, args=(src, dest, delete_original)).start()


def _hand_over(src: Path, dest: Path, delete_original: bool) -> None:
    """Start the installed copy (it waits for this one to let go), close this one, and tidy the downloaded copy."""
    if test_desktop("install-handover", f"{dest} (delete the original: {delete_original and not _same(src, dest)})"):
        return
    from .launcher import spawn_detached
    try:
        spawn_detached([str(dest), "--supervise", "--open", "--handover"])
    except OSError as e:
        log(f"Could not start the installed copy: {e}")
        return
    if delete_original and not _same(src, dest):
        _delete_later(src)
    if quit_hook:
        quit_hook()


# ------------------------------------------------------------------ uninstalling

def _stop_running() -> bool:
    """Ask a running Voidrec to quit (it saves a game in progress first) and wait until it has. False if it would not."""
    import json
    import time
    import urllib.request
    from .launcher import is_running, viewer_url
    if not is_running():
        return True
    try:
        req = urllib.request.Request(viewer_url() + "/api/quit", method="POST", data=b"{}",
                                     headers={"X-Voidrec": "1", "Content-Type": "application/json"})
        json.loads(urllib.request.urlopen(req, timeout=5).read().decode())
    except Exception as e:
        log(f"Uninstall: the running Voidrec could not be asked to quit ({e}).")
        return False
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if not is_running():
            return True
        time.sleep(0.5)
    return False


def remove_data(data: Path) -> None:
    """Delete what Voidrec itself keeps in its data folder - the settings, the lists of the games and clips, logs, caches -, and the
    folder if nothing else is in it. Something else can be: the games folder itself (one without a drive in config.json is one in
    here; until Jan 2027 so was one typed in Settings). So never a video either, whatever that folder is called ("library")."""
    files, folders = [*data.glob("config.json*")], []
    for name in ("cache", "logs", "reports", "library/games", "library/clips"):
        for folder, _, names in os.walk(data / name, topdown=False):
            files += [Path(folder, n) for n in names if not n.lower().endswith((".mp4", ".mkv", ".mka"))]
            folders.append(folder)
    for f in files:
        with contextlib.suppress(OSError):        # (it is open somewhere)
            os.unlink(f)
    for d in (*folders, data / "library", data):
        with contextlib.suppress(OSError):        # (something is left in it)
            os.rmdir(d)


def uninstall() -> int:
    """`voidrec.exe --uninstall` (Windows' Apps & features runs it). Returns the exit code."""
    from . import notifications, pins, winsys
    here = install_dir()
    if not installed_exe().is_file():
        winsys.message_box("Voidrec is not installed on this PC (this copy runs on its own).\n\nTo remove it, just delete "
                           "voidrec.exe.", NAME, 0x40)
        return 1
    if winsys.message_box("Remove Voidrec from this PC?\n\nYour games and clips are not touched.", "Uninstall Voidrec",
                          0x4 | 0x20 | 0x100) != 6:       # question mark, Yes/No, "No" is the default
        return 0
    wipe = winsys.message_box("Also delete Voidrec's settings and the list of your games?\n\nYour video files stay where they "
                              "are either way. Choose No if you may install Voidrec again later.", "Uninstall Voidrec",
                              0x4 | 0x20 | 0x100) == 6
    if not _stop_running():
        winsys.message_box("Voidrec is still running and would not close. Quit it from its tray icon, then try again.",
                           "Uninstall Voidrec", 0x30)
        return 1
    log(f"Uninstalling Voidrec from {here} (delete settings: {wipe}).")
    exe = installed_exe()
    for where in SHORTCUT_FOLDERS:
        remove_shortcut(where, exe)
    remove_uninstall_entry()
    winsys.sync_autostart(False)
    notifications.forget()
    pins.forget()
    if wipe and not test_desktop("remove-data", str(DATA)):
        remove_data(DATA)
    running_here = FROZEN and _same(Path(sys.executable), exe)
    for f in sorted(here.glob("*"), key=lambda p: p.name):          # everything but this very program, if it is that one
        if running_here and _same(f, exe):
            continue
        try:
            shutil.rmtree(f) if f.is_dir() else f.unlink()
        except OSError as e:
            log(f"Uninstall: could not remove {f}: {e}")
    if not running_here:
        try:
            here.rmdir()
        except OSError:
            pass
    winsys.message_box("Voidrec was removed. Your games and clips were not touched.", "Uninstall Voidrec", 0x40)
    if running_here:
        # only now: while the box is open this program is still running, and a delete command that starts earlier
        # gives up after its minute (the exe was left behind, and Voidrec then thought it was still installed)
        _delete_later(exe, remove_dir=True)
    return 0
