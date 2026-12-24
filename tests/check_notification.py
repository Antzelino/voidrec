"""By hand, not part of run_all (for a minute or two it uses the real mouse and shows real notifications): one of Voidrec's
notifications is clicked, where it pops up or later in Windows' notification panel. Does Voidrec come up in front of the other
windows, with the keyboard, on the game the notification was about - however its window was left, and also when Voidrec is
not running any more? Run it after changing voidrec/notifications.py or how the window comes to the front (voidrec/winsys.py),
and leave the mouse alone.

    py tests/check_notification.py               # everything once
    py tests/check_notification.py panel         # only the panel (or: popup, or one of SITUATIONS)
    py tests/check_notification.py popup closed 5

Voidrec is played by a second process: the real app with its real page and three made-up games, in the test copy
(tests/.work/proj) and under a name of its own. Your Voidrec, its window, its notifications and your games are not touched, and
nothing is clicked but this test's own notifications, its own window that plays another program, and the panel's button."""
import ctypes
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import winreg
from ctypes import POINTER, byref, c_int, c_void_p, wintypes
from pathlib import Path

from common import BASE, PROJ, SHOTS, ffmpeg

os.environ.pop("VOIDREC_TEST_DESKTOP_LOG", None)      # (real notifications and a real window, for once)
TITLE, OTHER = "Voidrec (notification check)", "Another program (notification check)"
APP_ID, CLASS_ID = "Voidrec.NotificationCheck", "{0B9D0E0C-6B0F-4E0B-9C55-7A9B7B1F3A52}"
SAID, TESTER = PROJ / "said.txt", PROJ / "tester.pid"
SITUATIONS = {"behind": "its window is behind another program's",
              "minimised": "its window is minimised",
              "maximised": "its window is maximised, behind another program's",
              "closed": "its window is closed (Voidrec is only in the tray)",
              "quit": "Voidrec is not running any more"}
PLACES = {"popup": "clicked where it pops up", "panel": "clicked later in the panel"}
OTHER_COLOUR = 0xC8F0FA         # 0xBBGGRR
OTHER_PROGRAM = f"""import os, sys, threading, tkinter
threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()       # it never outlives this test
window = tkinter.Tk()
window.title({OTHER!r})
window.configure(bg="#faf0c8")
window.state("zoomed")
window.mainloop()"""


# ------------------------------------------------------------------ Voidrec's part

def voidrec_part() -> None:
    """The real app. What it says goes into a file, orders come as web pages: Windows starts it too, after a click."""
    sys.path.insert(0, str(PROJ))
    sys.stdout = sys.stderr = open(SAID, "a", buffering=1, encoding="utf-8", errors="replace")
    from flask import request
    from voidrec import app, diag, install, notifications, server, status, winsys
    notifications.APP_ID, notifications.CLASS_ID, winsys.PAGE_TITLE = APP_ID, CLASS_ID, TITLE
    winsys.sync_autostart = lambda on: None           # (never the real start-up list)
    winsys.launch_command = lambda *args: [winsys.gui_python(), str(Path(__file__).resolve()), "--voidrec", *args]
    install.other_copy_installed = lambda: False
    diag.log_system = lambda: None
    voidrec = app.App()

    @server.app.get("/check/<order>")
    def obey(order):
        print(f"<{order}>")
        if order == "notify":
            status.notify(request.args["title"], request.args["text"], request.args["level"], request.args.get("game"))
        elif order == "open":
            voidrec.open_viewer()
        elif order == "quit":
            voidrec.quit()
        return "ok"

    @server.app.after_request
    def look(answer):
        if request.path.startswith("/api/games/") and request.path.count("/") == 3:
            print(f"<shows {request.path.rsplit('/', 1)[1]}>")
        elif request.path == "/" and answer.status_code == 200:
            answer.direct_passthrough = False
            page = answer.get_data(as_text=True).replace("<title>Voidrec</title>", f"<title>{TITLE}</title>")
            answer.set_data(page + "<script>addEventListener('keydown', () => fetch('/check/key'))</script>")
        return answer

    def end_with_the_test():
        tester = kernel32.OpenProcess(0x100000, False, int(TESTER.read_text()))       # SYNCHRONIZE
        kernel32.WaitForSingleObject(tester, 0xFFFFFFFF)
        voidrec.quit()
    threading.Thread(target=end_with_the_test, daemon=True).start()
    code = voidrec.run()
    print("<gone>")
    os._exit(code)


# ------------------------------------------------------------------ the user's part: windows, mouse, keys

HWND = wintypes.HWND
user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
kernel32, dwmapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("dwmapi")
WINDOWS_OF = ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, wintypes.LPARAM)
for f in (user32.GetForegroundWindow, user32.WindowFromPoint, user32.GetAncestor, user32.FindWindowExW, user32.GetDC):
    f.restype = HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.GetAncestor.argtypes = [HWND, wintypes.UINT]
user32.FindWindowExW.argtypes = [HWND, HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.ShowWindow.argtypes = [HWND, c_int]
user32.SetWindowPos.argtypes = [HWND, HWND, *[c_int] * 4, wintypes.UINT]
user32.PostMessageW.argtypes = [HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
for f in (user32.IsWindowVisible, user32.IsIconic):
    f.argtypes = [HWND]
gdi32.GetPixel.argtypes = [HWND, c_int, c_int]
gdi32.GetPixel.restype = wintypes.DWORD
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, c_void_p]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def wait_for(fn, seconds, step=0.03):
    end = time.monotonic() + seconds
    while True:
        value = fn()
        if value or time.monotonic() > end:
            return value
        time.sleep(step)


def program(hwnd) -> str:
    pid, path, n = wintypes.DWORD(), ctypes.create_unicode_buffer(400), wintypes.DWORD(400)
    user32.GetWindowThreadProcessId(HWND(hwnd), byref(pid))
    p = kernel32.OpenProcess(0x1000, False, pid.value)      # PROCESS_QUERY_LIMITED_INFORMATION
    if p:
        kernel32.QueryFullProcessImageNameW(p, 0, path, byref(n))
        kernel32.CloseHandle(p)
    return path.value.rsplit("\\", 1)[-1]


def titled(title):
    found, buf = [], ctypes.create_unicode_buffer(200)

    def each(hwnd, _):
        user32.GetWindowTextW(HWND(hwnd), buf, 200)
        if buf.value == title and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True
    user32.EnumWindows(WINDOWS_OF(each), 0)
    return found[0] if found else None


def place(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(HWND(hwnd), byref(r))
    return r.left, r.top, r.right, r.bottom


def under(x, y):
    return user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), 2)      # GA_ROOT


def on_top(hwnd) -> bool:
    """Is it what you see - in the middle and near all its edges?"""
    if user32.IsIconic(hwnd):
        return False
    left, top, right, bottom = place(hwnd)
    return all(under(left + (right - left) * x // 10, top + (bottom - top) * y // 10) == hwnd for x in (1, 5, 9) for y in (1, 5, 9))


def click(x, y):
    user32.SetCursorPos(x, y)
    time.sleep(0.1)
    user32.mouse_event(0x2, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x4, 0, 0, 0, 0)


def press(*keys):
    for key in keys:
        user32.keybd_event(key, 0, 0, 0)
    for key in reversed(keys):
        user32.keybd_event(key, 0, 2, 0)


def picture(box, name) -> None:
    left, top = max(box[0], 0), max(box[1], 0)          # (the main screen only: a maximised window goes beyond its edges)
    right, bottom = min(box[2], user32.GetSystemMetrics(0)), min(box[3], user32.GetSystemMetrics(1))
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-f", "gdigrab", "-draw_mouse", "0", "-offset_x", str(left), "-offset_y", str(top),
                    "-video_size", f"{right - left}x{bottom - top}", "-i", "desktop", "-frames:v", "1", str(SHOTS / f"{name}.png")],
                   stdin=subprocess.DEVNULL)


# ------------------------------------------------------------------ ... and Windows' notifications

class Reader:
    """Reads what Windows' notifications say and where, as a screen reader does (UI Automation): another program's must
    never be clicked by mistake."""

    def __init__(self):
        from voidrec.procaudio import GUID, _call, _check, _guid, _release
        self.call, self.release = _call, _release
        ole32, self.strings = ctypes.WinDLL("ole32"), ctypes.WinDLL("oleaut32")
        self.strings.SysFreeString.argtypes = [c_void_p]
        ole32.CoInitializeEx(None, 0)
        ole32.CoCreateInstance.argtypes = [POINTER(GUID), c_void_p, wintypes.DWORD, POINTER(GUID), POINTER(c_void_p)]
        self.uia, self.all = c_void_p(), c_void_p()
        _check(ole32.CoCreateInstance(byref(_guid("ff48dba4-60ef-4201-aa87-54103eef594e")), None, 1,
                                      byref(_guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")), byref(self.uia)), "UI Automation")
        _call(self.uia, 21, (POINTER(c_void_p), byref(self.all)))         # CreateTrueCondition

    def texts(self, hwnd) -> dict:
        """{text: (left, top, right, bottom)} of everything that says something in this window."""
        out, root, found, n = {}, c_void_p(), c_void_p(), c_int()
        self.call(self.uia, 6, (HWND, hwnd), (POINTER(c_void_p), byref(root)))      # ElementFromHandle
        if root and self.call(root, 6, (c_int, 4), (c_void_p, self.all), (POINTER(c_void_p), byref(found))) >= 0 and found:     # FindAll
            self.call(found, 3, (POINTER(c_int), byref(n)))
            for i in range(n.value):
                part, name, box = c_void_p(), c_void_p(), wintypes.RECT()
                if self.call(found, 4, (c_int, i), (POINTER(c_void_p), byref(part))) < 0 or not part:
                    continue
                self.call(part, 23, (POINTER(c_void_p), byref(name)))
                self.call(part, 43, (POINTER(wintypes.RECT), byref(box)))
                if name:
                    out[ctypes.wstring_at(name)] = box.left, box.top, box.right, box.bottom
                    self.strings.SysFreeString(name)
                self.release(part)
        self.release(found)
        self.release(root)
        return out


def shell_window(panel: bool):
    """The notification panel, or the pop-up, if it is on the screen."""
    hwnd, hidden = None, wintypes.DWORD()
    while hwnd := user32.FindWindowExW(None, hwnd, "Windows.UI.Core.CoreWindow", None):
        dwmapi.DwmGetWindowAttribute(HWND(hwnd), 14, byref(hidden), 4)       # DWMWA_CLOAKED: not on the screen
        _, top, _, bottom = place(hwnd)
        if not hidden.value and bottom - top > 50 and (bottom - top > 600) == panel and program(hwnd) == "ShellExperienceHost.exe":
            return hwnd
    return None


def find(reader, title, panel: bool):
    """Where the notification with this title is, in the panel or the pop-up (None = it is not there)."""
    hwnd = shell_window(panel)
    return next((box for text, box in reader.texts(hwnd).items() if text.endswith(title)), None) if hwnd else None     # (a problem's has a sign before it)


def open_panel() -> bool:
    """A click on its button at the end of the taskbar."""
    bar = user32.FindWindowExW(None, None, "Shell_TrayWnd", None)
    button = user32.FindWindowExW(user32.FindWindowExW(bar, None, "TrayNotifyWnd", None), None, "TrayButton", None)
    if not shell_window(True):
        if button and user32.IsWindowVisible(button):
            left, top, right, bottom = place(button)
            click((left + right) // 2, (top + bottom) // 2)
        else:
            press(0x5B, 0x41)       # Win + A
    return bool(wait_for(lambda: shell_window(True), 4))


def close_panel() -> None:
    if shell_window(True):
        press(0x5B, 0x41)
        wait_for(lambda: not shell_window(True), 4)


def make_room() -> None:
    """Another program's notification can stay on the screen, and Windows shows the next only after it. Opening the panel
    moves it in there: it is not lost, and nothing of it is clicked."""
    if shell_window(False):
        print("      (moving another program's notification into the panel first)")
        open_panel()
        time.sleep(0.5)
        close_panel()
        time.sleep(0.5)


# ------------------------------------------------------------------ the rounds

class Voidrec:
    """Orders to the other process, and what it said since the last one."""

    def __init__(self):
        SAID.write_text("")
        TESTER.write_text(str(os.getpid()))
        self.seen = 0
        subprocess.Popen([sys.executable, __file__, "--voidrec"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not self.hear("Viewer running", 30):
            raise SystemExit("Voidrec's part did not start:\n" + self.said())

    @staticmethod
    def said() -> str:
        return SAID.read_text(encoding="utf-8", errors="replace")

    def tell(self, order, **about) -> None:
        self.seen = len(self.said())
        urllib.request.urlopen(f"{BASE}/check/{order}?{urllib.parse.urlencode(about)}", timeout=10).read()

    def hear(self, words, seconds) -> bool:
        return bool(wait_for(lambda: words in self.said()[self.seen:], seconds))

    def shows(self) -> str:
        """The game the page opened last."""
        return self.said()[self.seen:].rpartition("<shows ")[2].partition(">")[0]


def notify_and_find(reader, voidrec, where, title, game, warning):
    """A notification, and where to click it. Returns (box, "") or (None, what went wrong)."""
    text = "The test clicks this by itself."
    for _ in range(3):
        make_room()
        voidrec.tell("notify", title=title, text=text, level="warning" if warning else "info", game=game)
        box = wait_for(lambda: find(reader, title, False), 5)
        if box and where == "popup":
            time.sleep(1.2)         # (it slides in; Windows ignores a click before it is there)
            box, screen = find(reader, title, False), user32.GetDC(None)
            if not box:
                print("      (another program's notification took its place; once more)")
                continue
            drawn = all(gdi32.GetPixel(screen, x, box[1] - 3) not in (OTHER_COLOUR, 0xFFFFFFFF) for x in (box[0], box[2]))
            user32.ReleaseDC(HWND(None), HWND(screen))
            if drawn:
                picture(place(shell_window(False)), "notification_popup" + ("_warning" if warning else ""))
                return box, ""
            print("      (Windows says it shows the notification but draws nothing: Windows' own fault; once more)")
        elif box:
            return box, ""
    return None, "the notification did not pop up (Focus assist?)"


def round_of(reader, voidrec, other, where, situation, game, n) -> str:
    """One round. Returns what is wrong, or ""."""
    window = titled(TITLE)
    if not window:
        voidrec.tell("open")
        window = wait_for(lambda: titled(TITLE), 30)
        if not window or not voidrec.hear("<shows ", 30):
            return "the window did not open"
        time.sleep(1)
    if situation == "closed":
        user32.PostMessageW(window, 0x10, 0, 0)     # WM_CLOSE
        if not wait_for(lambda: not titled(TITLE), 10):
            return "the window did not close"
    else:
        user32.ShowWindow(window, {"minimised": 6, "maximised": 3}.get(situation, 9))

    # the user is busy in another program
    for level in (-1, -2):
        user32.SetWindowPos(other, level, 0, 0, 0, 0, 0x13)
    left, top, right, bottom = place(other)
    x, y = (left + right) // 2, (top + bottom) // 2
    if not wait_for(lambda: under(x, y) == other, 3):
        return "the other program's window is covered"
    click(x, y)
    if not wait_for(lambda: user32.GetForegroundWindow() == other, 3):
        return "the other program's window did not become the active one"

    title = f"Notification check {n}"
    box, why = notify_and_find(reader, voidrec, where, title, game, warning=bool(n % 2))
    if why:
        return why
    if where == "panel":
        if situation == "behind":       # (once really missed; else the panel is opened at once, which moves it there too)
            wait_for(lambda: not shell_window(False), 30)
        if situation == "quit":
            voidrec.tell("quit")
            if not voidrec.hear("<gone>", 30):
                return "Voidrec did not quit"
            time.sleep(1)
        if not open_panel():
            return "the panel did not open"
        time.sleep(0.8)
        box = wait_for(lambda: find(reader, title, True), 5)
        if not box:
            return "the notification is not in the panel"
        if situation == "behind":
            picture((box[0] - 16, box[1] - 60, box[2] + 16, box[3] + 60), "notification_panel")
    voidrec.seen = len(voidrec.said())
    click((box[0] + box[2]) // 2, (box[1] + box[3]) // 2)
    clicked = time.monotonic()
    seen = active = None
    while time.monotonic() - clicked < (40 if situation == "quit" else 15) and not (seen and active):
        step = int((time.monotonic() - clicked) * 100)
        user32.mouse_event(0x1, (step // 8 % 2) * 2 - 1, 0, 0, 0)       # (a hand never holds the mouse still)
        window = titled(TITLE)
        if window and not seen and on_top(window):
            seen = time.monotonic() - clicked
        if window and not active and user32.GetForegroundWindow() == window:
            active = time.monotonic() - clicked
        time.sleep(0.01)
    right_game = wait_for(lambda: voidrec.shows() == game, 15 if window else 0)
    time.sleep(1)       # and it stays so
    front, keys = user32.GetForegroundWindow(), False
    if window and front == window:
        press(0x7C)     # F13: does nothing anywhere, but the page says that it came
        keys = voidrec.hear("<key>", 3)
        picture(place(window), "notification_opened")
    print(f"      on top after {seen and round(seen, 2)} s, active after {active and round(active, 2)} s, keys arrive: {keys}, "
          f"on the right game: {right_game}")
    close_panel()
    if not (window and seen and on_top(window)):
        return f"the window is not on top (in front: {program(front)})"
    if not (active and keys):
        return "the window is on top but does not have the keyboard"
    return "" if right_game else f"it shows another game ({voidrec.shows()})"


def main() -> int:
    import psutil
    if any(p.info["name"] == "League of Legends.exe" for p in psutil.process_iter(["name"])):
        print("A League game is running: not now.")
        return 2
    started, asked, rounds = time.monotonic(), sys.argv[1:], next((int(a) for a in sys.argv[1:] if a.isdigit()), 1)
    places = [p for p in PLACES if p in asked] or list(PLACES)
    situations = [s for s in SITUATIONS if s in asked] or list(SITUATIONS)
    plan = [(p, s) for p in places for s in situations if (p, s) != ("popup", "quit")] * rounds
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    kernel32.SetThreadExecutionState(0x80000003)        # the screen stays on
    subprocess.run([sys.executable, str(Path(__file__).with_name("fixture.py"))], check=True, stdout=subprocess.DEVNULL)
    # (without its answers the page waits seconds for champion pictures, and what it says about a key comes as late)
    pictures = subprocess.Popen([sys.executable, str(Path(__file__).with_name("mock_ddragon.py"))])
    sys.path.insert(0, str(PROJ))
    from voidrec import notifications
    notifications.APP_ID, notifications.CLASS_ID = APP_ID, CLASS_ID
    games = sorted((f.stem for f in (PROJ / "games").glob("*.mp4")), reverse=True)      # (the page opens the newest by itself)
    other = subprocess.Popen([sys.executable, "-c", OTHER_PROGRAM], stdin=subprocess.PIPE)
    voidrec, bad = Voidrec(), 0
    try:
        reader, window = Reader(), wait_for(lambda: titled(OTHER), 15)
        for n, (where, situation) in enumerate(plan, start=1):
            why = round_of(reader, voidrec, window, where, situation, games[n % len(games)], n)
            bad += bool(why)
            print(("FAIL  " if why else "ok    ") + f"{PLACES[where]}, {SITUATIONS[situation]}" + (f": {why}" if why else ""), flush=True)
    finally:
        other.kill()
        pictures.kill()
        if bad:
            print("\nWhat Voidrec said:\n  " + "\n  ".join(voidrec.said().splitlines()[-40:]))
        try:
            voidrec.tell("quit")
            voidrec.hear("<gone>", 30)
        except OSError:
            pass            # (it was not running)
        notifications.forget()
    left = []
    for key in (rf"{notifications.CLASSES}\AppUserModelId\{APP_ID}", rf"{notifications.CLASSES}\CLSID\{CLASS_ID}", rf"{notifications.SETTINGS}\{APP_ID}"):
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, key))
            left.append(key)
        except FileNotFoundError:
            pass
    print(("FAIL  still in the registry: " + ", ".join(left)) if left else "ok    uninstalling leaves nothing of it in the registry")
    print(f"\n{len(plan) - bad} of {len(plan)} rounds good, in {time.monotonic() - started:.0f} s. Pictures: {SHOTS}\\notification_*.png")
    return 1 if bad or left else 0


if __name__ == "__main__":
    if "--voidrec" in sys.argv:
        voidrec_part()
    else:
        sys.exit(main())
