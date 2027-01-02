"""Windows integration: start with Windows, message boxes, opening the viewer.

Standard library only (the launcher uses it before the packages are installed). Under the test runner every action is
only written to the test desktop log (see util.test_desktop), so tests never change the owner's PC."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import oldname
from .config import DATA, FROZEN, ROOT
from .util import log, short_error, test_desktop

WINDOWS = sys.platform.startswith("win")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "voidrec"
ENTRY = ROOT / "app.pyw"
PAGE_TITLE = "Voidrec"      # the viewer's <title>; used to find its browser window
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def gui_python() -> str:
    """The windowless Python (pythonw.exe) next to the one running now: Voidrec runs in the background with no console."""
    exe = Path(sys.executable)
    if WINDOWS:
        w = exe.with_name("pythonw.exe")
        if w.is_file():
            return str(w)
    return str(exe)


def console_python() -> str:
    exe = Path(sys.executable)
    if WINDOWS and exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").is_file():
        return str(exe.with_name("python.exe"))
    return str(exe)


def _quote(args) -> str:
    return subprocess.list2cmdline([str(a) for a in args])


def launch_command(*args) -> list:
    """The command that starts Voidrec itself (with these arguments): voidrec.exe when packaged, else
    pythonw app.pyw. Used for the start-up entry and the launcher's child processes."""
    if FROZEN:
        return [sys.executable, *args]
    return [gui_python(), str(ENTRY), *args]


# ------------------------------------------------------------------ start with Windows

def autostart_command() -> str:
    return _quote(launch_command("--autostart"))


def sync_autostart(enabled: bool) -> None:
    """Make the Windows start-up list match the setting (and point at this folder and this Python)."""
    if test_desktop("autostart", f"{'on' if enabled else 'off'} {autostart_command() if enabled else ''}".strip()):
        return
    if not WINDOWS:
        return
    from . import install
    if enabled and install.other_copy_installed():
        log("Start with Windows: this copy runs beside an installed one, which keeps the start-up entry.")
        return
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            try:
                current = winreg.QueryValueEx(k, RUN_VALUE)[0]
            except OSError:
                current = None
            try:
                winreg.DeleteValue(k, oldname.OLD)     # the entry under the old name would start the old program
                log("Removed the start-up entry of lolrec, Voidrec's old name.")
            except OSError:
                pass
            if enabled and current != autostart_command():
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
            elif not enabled and current is not None:
                winreg.DeleteValue(k, RUN_VALUE)
    except OSError as e:
        log(f"Could not change the Windows start-up list: {e}")


# ------------------------------------------------------------------ messages

def message_box(text: str, title: str = "Voidrec", flags: int = 0x40) -> int:
    """A Windows message box (0x40 = information icon, 0x30 = warning, 0x10 = error; + 0x4 = Yes/No buttons).
    Returns the button pressed (6 = Yes, 7 = No, 1 = OK)."""
    if test_desktop("messagebox", f"{title}: {text}"):
        return 6
    if not WINDOWS:
        print(f"{title}: {text}")
        return 1
    import ctypes
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags | 0x10000)   # 0x10000: in front


def open_file(path) -> None:
    """Open a file with its usual program (the log in Notepad)."""
    if test_desktop("open-file", path):
        return
    if WINDOWS:
        os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ------------------------------------------------------------------ Recycle Bin

class Declined(OSError):
    """Windows asked whether to delete the file for good, and the answer was No."""


def has_bin(folder) -> bool:
    """Does what is deleted in this folder go to the Recycle Bin? Windows has one only on the PC's own drives (USB hard disks
    too), not on network drives and USB sticks: what is deleted there is gone, so Voidrec has to say that before."""
    log_file = os.environ.get("VOIDREC_TEST_DESKTOP_LOG")
    if log_file:                           # tests: this file says that there is none
        return not Path(log_file).with_suffix(".nobin").exists()
    if not WINDOWS:
        return False
    import ctypes
    root = os.path.splitdrive(os.path.abspath(folder))[0] + "\\"          # X:\ or \\server\share\
    return not root.startswith("\\\\") and ctypes.WinDLL("kernel32").GetDriveTypeW(ctypes.c_wchar_p(root)) not in (2, 4)     # removable, network


def recycle(path) -> None:
    """Move a file or folder to the Recycle Bin, as Explorer's Delete does. Raises OSError if it is still there after
    (e.g. it is open somewhere). If it cannot go there (the bin is switched off for that drive, the file is too big for it),
    Windows asks whether to delete it for good: Declined if the answer was No."""
    path = Path(path).resolve()
    log_file = os.environ.get("VOIDREC_TEST_DESKTOP_LOG")
    if test_desktop("recycle", path):      # tests: a folder of their own stands in for the Recycle Bin
        bin_dir = Path(log_file).with_suffix(".bin")
        bin_dir.mkdir(exist_ok=True)
        os.replace(path, bin_dir / path.name)
        return
    if not WINDOWS:
        raise OSError("the Recycle Bin is only on Windows")
    import ctypes
    from ctypes import wintypes

    class OPERATION(ctypes.Structure):      # SHFILEOPSTRUCTW
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                    ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]

    names = ctypes.create_unicode_buffer(str(path) + "\0")     # a list of names: ends with an empty one
    # delete (3): into the bin (0x40), no window about errors or progress (0x400 0x4), ask if it cannot go there (0x4000).
    # Never with "no questions" (0x10): then Windows does not ask that either, and the file is gone without a word (tried on a
    # network path in Jan 2027; it was like that until then). Moving a file to the bin it does not ask about anyway, unless the user
    # has set the bin to "Display delete confirmation dialog".
    op = OPERATION(_viewer_in_front(), 3, ctypes.cast(names, ctypes.c_void_p), None, 0x40 | 0x400 | 0x4 | 0x4000)
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx(None, 2)
    try:
        failed = ctypes.WinDLL("shell32").SHFileOperationW(ctypes.byref(op))
    finally:
        ole32.CoUninitialize()
    if op.fAnyOperationsAborted:          # (the question was answered No, or closed. A file that is open or protected is no such case)
        raise Declined(f"{path.name} was not deleted: the answer to Windows' question was No")
    if failed or path.exists():
        raise OSError(f"could not move {path.name} to the Recycle Bin (is it still open somewhere?)")


def _viewer_in_front():
    """Voidrec's window (or the browser tab showing it) if it is the one in front, else None: a window of Windows' own that belongs
    to it opens on top of it."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    hwnd, text = user32.GetForegroundWindow(), ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, text, 256)
    return hwnd if text.value.startswith(PAGE_TITLE) else None


# ------------------------------------------------------------------ choosing a folder

def pick_folder(start: str = "", title: str = "Choose a folder"):
    """Windows' own "select folder" window, opened at `start`. Returns the chosen folder, or None if it was closed.
    Blocks until then."""
    log_file = os.environ.get("VOIDREC_TEST_DESKTOP_LOG")
    if test_desktop("pick-folder", start):      # tests: the "chosen" folder is in a file next to the log
        answer = Path(log_file).with_suffix(".pick")
        return answer.read_text(encoding="utf-8").strip() or None if answer.is_file() else None
    if not WINDOWS:
        raise OSError("choosing a folder only works on Windows")
    result = {}

    def run():      # (a thread of its own: the window needs one set up for it)
        try:
            result["path"] = _folder_dialog(start, title)
        except Exception as e:
            result["error"] = e
    t = threading.Thread(target=run, name="pick-folder")
    t.start()
    t.join()
    if "error" in result:
        raise OSError(f"could not open the folder window: {result['error']}")
    return result.get("path")


def _folder_dialog(start: str, title: str):
    import ctypes
    from ctypes import POINTER, byref, c_void_p, wintypes
    from .procaudio import GUID, _call, _check, _guid, _release
    ole32, shell32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("shell32")
    ole32.CoCreateInstance.argtypes = [POINTER(GUID), c_void_p, wintypes.DWORD, POINTER(GUID), POINTER(c_void_p)]
    ole32.CoTaskMemFree.argtypes = [c_void_p]
    shell32.SHCreateItemFromParsingName.argtypes = [wintypes.LPCWSTR, c_void_p, POINTER(GUID), POINTER(c_void_p)]
    item_id = _guid("43826d1e-e718-42ee-bc55-a1e261c37bfe")        # IShellItem
    ole32.CoInitializeEx(None, 2)      # apartment-threaded
    dialog, first, chosen = c_void_p(), c_void_p(), c_void_p()
    try:
        _check(ole32.CoCreateInstance(byref(_guid("dc1c5a9c-e88a-4dde-a5a1-60f82a20aef7")), None, 1,   # FileOpenDialog
                                      byref(_guid("d57c7288-d4ad-4768-be02-9d969532d960")), byref(dialog)), "folder window")
        options = wintypes.DWORD()
        _check(_call(dialog, 10, (POINTER(wintypes.DWORD), byref(options))), "folder window")
        _check(_call(dialog, 9, (wintypes.DWORD, options.value | 0x20 | 0x40)), "folder window")   # folders, on a drive
        _call(dialog, 17, (wintypes.LPCWSTR, title))
        # open where the folder is now; if it does not exist, as near to it as there is
        here = Path(start) if start else None
        while here and not here.is_dir():
            here = here.parent if here.parent != here else None
        if here and shell32.SHCreateItemFromParsingName(str(here), None, byref(item_id), byref(first)) >= 0:
            _call(dialog, 12, (c_void_p, first))
        hr = _call(dialog, 3, (wintypes.HWND, _viewer_in_front()))
        if hr & 0xFFFFFFFF == 0x800704C7:      # closed or Cancel
            return None
        _check(hr, "folder window")
        _check(_call(dialog, 20, (POINTER(c_void_p), byref(chosen))), "folder window")
        name = c_void_p()
        _check(_call(chosen, 5, (wintypes.DWORD, 0x80058000), (POINTER(c_void_p), byref(name))), "folder window")
        path = ctypes.wstring_at(name)
        ole32.CoTaskMemFree(name)
        return path
    finally:
        for obj in (chosen, first, dialog):
            _release(obj)
        ole32.CoUninitialize()


# ------------------------------------------------------------------ the viewer: Voidrec's own window

WINDOW_PROFILE = DATA / "cache" / "window"   # the app window's own settings (size, position); separate from your browsing


def _find_app_browser() -> Path | None:
    """Microsoft Edge (every Windows 10/11 has it) or Chrome. Either can show a web page as an "app" window: no tabs,
    no address bar, its own taskbar button."""
    import winreg
    for exe in ("msedge.exe", "chrome.exe"):
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                    path = Path(winreg.QueryValueEx(k, "")[0])
                    if path.is_file():
                        return path
            except OSError:
                pass
    roots = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for r in roots:
            if r and (Path(r) / rel).is_file():
                return Path(r) / rel
    return None


def _focus_viewer_window() -> bool:
    """If Voidrec's window is already open, bring it to the front and return True. (A browser tab that shows the viewer
    is left alone.)"""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        t = buf.value
        # Only Voidrec's own window (its title is exactly the page title; a browser tab would say "... - Google Chrome").
        if t == PAGE_TITLE:
            found.append(hwnd)
            return False
        return True
    user32.EnumWindows(proto(each), 0)
    if not found:
        return False
    hwnd = found[0]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)   # SW_RESTORE
    _bring_to_front(hwnd)
    return True       # it is open: never open a second one


def _bring_to_front(hwnd) -> None:
    """Windows allows this to the program the user just clicked something of (its tray icon, its notification) and refuses it
    to one in the background. The window is then still put above the others, which is always allowed, but without the keyboard."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    HWND = wintypes.HWND
    user32.GetForegroundWindow.restype = HWND
    user32.SetForegroundWindow.argtypes = [HWND]
    user32.SetWindowPos.argtypes = [HWND, HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    if user32.GetForegroundWindow() == hwnd or user32.SetForegroundWindow(hwnd):
        return
    for place in (-1, -2):      # HWND_TOPMOST, then HWND_NOTOPMOST: above all other windows, but not for ever
        user32.SetWindowPos(hwnd, place, 0, 0, 0, 0, 0x13)      # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    log("Voidrec's window was put on top, but Windows did not give it the keyboard.")


def prepare_window_profile() -> None:
    """Switch off Edge's pop-up over selected text, in the profile of Voidrec's window only (a page cannot do that, and your
    own Edge is not touched). Call before opening the window: a running Edge would overwrite the file."""
    path = WINDOW_PROFILE / "Default" / "Preferences"
    try:
        try:
            prefs = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            prefs = {}
        quick = prefs.setdefault("edge_quick_search", {})
        if quick.get("show_mini_menu") is False:
            return
        quick["show_mini_menu"] = False
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("Preferences.voidrec")
        tmp.write_text(json.dumps(prefs), encoding="utf-8")
        tmp.replace(path)
    except Exception as e:
        log(f"Could not set up the window's profile ({e}).")


DEFAULT_WINDOW = (1500, 920)
MIN_WINDOW = (800, 500)


def _work_area():
    """(left, top, right, bottom) of the main screen without the taskbar, or None."""
    try:
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0):   # SPI_GETWORKAREA
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return None


def _screens():
    """The rectangle that covers every screen (left, top, right, bottom), or None."""
    try:
        import ctypes
        m = ctypes.windll.user32.GetSystemMetrics
        left, top = m(76), m(77)       # SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN
        return left, top, left + m(78), top + m(79)
    except Exception:
        return None


def _saved_window_rect():
    """Where the window's profile remembers the app window was left: (left, top, width, height), or None when there is
    nothing usable (never opened, maximised, too small, or on a screen that is gone)."""
    try:
        prefs = json.loads((WINDOW_PROFILE / "Default" / "Preferences").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    def find(node):
        if isinstance(node, dict):
            if {"left", "top", "right", "bottom"} <= node.keys():
                return node
            for v in node.values():
                got = find(v)
                if got:
                    return got
        return None

    box = find(prefs.get("browser", {}).get("app_window_placement"))
    try:
        if not box or box.get("maximized"):
            return None
        left, top, w, h = box["left"], box["top"], box["right"] - box["left"], box["bottom"] - box["top"]
    except (TypeError, KeyError):
        return None
    if w < MIN_WINDOW[0] or h < MIN_WINDOW[1]:
        return None
    scr = _screens()
    if scr and not (left + 100 < scr[2] and left + w - 100 > scr[0] and top < scr[3] - 50 and top + 50 > scr[1]):
        return None
    return left, top, w, h


def _default_window_rect():
    """The first window: the default size (smaller if the screen is), in the middle of the main screen."""
    area = _work_area()
    w, h = DEFAULT_WINDOW
    if not area:
        return 10, 10, w, h
    aw, ah = area[2] - area[0], area[3] - area[1]
    w, h = min(w, aw), min(h, ah)
    return area[0] + (aw - w) // 2, area[1] + (ah - h) // 2, w, h


def app_window_command(url: str):
    """The command that opens Voidrec's window, or None if there is no Edge/Chrome."""
    exe = _find_app_browser() if WINDOWS else None
    if exe is None:
        return None
    # Edge does not reliably put an --app window back where it was left, so size and place are always given: the
    # remembered ones if there are usable ones, else the default in the middle of the main screen
    left, top, w, h = _saved_window_rect() or _default_window_rect()
    return [str(exe), f"--app={url}", f"--user-data-dir={WINDOW_PROFILE}",
            f"--window-size={w},{h}", f"--window-position={left},{top}",
            "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
            "--disable-features=Translate,msEdgeShoppingUI", "--disable-sync"]


def close_viewer() -> None:
    """Quitting Voidrec: close its window too, or it stays on screen with nothing behind it."""
    if test_desktop("close-viewer", ""):
        return
    if not WINDOWS:
        return
    try:
        close_app_windows()
    except Exception as e:
        log(f"Could not close Voidrec's window ({e}).")


def close_app_windows() -> int:
    """Press the X of every window of the browser that uses Voidrec's window profile - never your own Edge/Chrome or a
    tab in it, which use other profiles. Returns how many there were."""
    import ctypes
    from ctypes import wintypes

    import psutil
    user32 = ctypes.windll.user32
    mine = f"--user-data-dir={WINDOW_PROFILE}".lower()
    ours, found = {}, []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if name.value != "Chrome_WidgetWin_1" or not user32.IsWindowVisible(hwnd):   # (Edge's and Chrome's windows)
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in ours:
            try:
                ours[pid.value] = any(a.lower() == mine for a in psutil.Process(pid.value).cmdline())
            except psutil.Error:
                ours[pid.value] = False
        if ours[pid.value]:
            found.append(hwnd)
        return True
    user32.EnumWindows(proto(each), 0)
    for hwnd in found:
        user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)     # WM_CLOSE
    return len(found)


def open_viewer(url: str) -> None:
    """Show Voidrec: bring its window to the front if it is open, else open it (a plain browser tab if this PC has no
    Edge or Chrome)."""
    if test_desktop("open-viewer", url):
        return
    try:
        if WINDOWS and _focus_viewer_window():
            return
    except Exception as e:
        log(f"Could not bring Voidrec's window to the front ({short_error(e)}).")
    cmd = app_window_command(url)
    if cmd:
        prepare_window_profile()
        try:
            subprocess.Popen(cmd, creationflags=0x00000008 | 0x00000200,   # detached: it lives on if Voidrec restarts
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            log(f"Could not open the app window ({e}); using the browser instead.")
        else:
            for _ in range(150):        # (Voidrec may bring a window to the front after a click; Edge by itself may not)
                time.sleep(0.1)
                if _focus_viewer_window():
                    return
            log("Voidrec's window did not appear within 15 s.")
            return
    webbrowser.open(url)
