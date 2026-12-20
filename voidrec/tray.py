"""The tray icon (notification area, bottom right of the taskbar), with plain Windows API calls - no extra packages.

Left-click opens the viewer; right-click shows the menu. The icon's dot turns red while a game is being recorded,
its tooltip says what Voidrec is doing, and it shows Windows notifications ("Game saved", problems).
It also gives Voidrec's window its taskbar icon (WindowIcon).
All window work happens on the thread that calls run(); other threads use update()/notify(), which hand the work over."""
from __future__ import annotations

import ctypes
import subprocess
import threading
import zlib
from ctypes import wintypes as W

from . import icon, winsys
from .config import DATA
from .util import log

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

WM_DESTROY, WM_CLOSE, WM_COMMAND, WM_NULL = 0x0002, 0x0010, 0x0111, 0x0000
WM_QUERYENDSESSION, WM_ENDSESSION = 0x0011, 0x0016
WM_GETICON, WM_SETICON, WM_TIMER = 0x007F, 0x0080, 0x0113
WM_LBUTTONUP, WM_RBUTTONUP, WM_CONTEXTMENU = 0x0202, 0x0205, 0x007B
WM_APP = 0x8000
WM_TRAY, WM_WAKE = WM_APP + 1, WM_APP + 2
NIN_BALLOONUSERCLICK = 0x0400 + 5
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO, NIF_SHOWTIP = 0x1, 0x2, 0x4, 0x10, 0x80
NIIF_INFO, NIIF_WARNING = 0x1, 0x2
MF_STRING, MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 0x0, 0x1, 0x8, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
SM_CXSMICON = 49


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HICON), ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128), ("dwState", W.DWORD),
                ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256), ("uVersion", W.UINT),
                ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD), ("guidItem", GUID), ("hBalloonIcon", W.HICON)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


_sig(user32.DefWindowProcW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.RegisterClassW, W.ATOM, ctypes.POINTER(WNDCLASSW))
_sig(user32.CreateWindowExW, W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
_sig(user32.DestroyWindow, W.BOOL, W.HWND)
_sig(user32.GetMessageW, W.BOOL, ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
_sig(user32.TranslateMessage, W.BOOL, ctypes.POINTER(W.MSG))
_sig(user32.DispatchMessageW, LRESULT, ctypes.POINTER(W.MSG))
_sig(user32.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.PostQuitMessage, None, ctypes.c_int)
_sig(user32.RegisterWindowMessageW, W.UINT, W.LPCWSTR)
_sig(user32.CreatePopupMenu, W.HMENU)
_sig(user32.AppendMenuW, W.BOOL, W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR)
_sig(user32.SetMenuDefaultItem, W.BOOL, W.HMENU, W.UINT, W.UINT)
_sig(user32.TrackPopupMenu, W.BOOL, W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.LPVOID)
_sig(user32.DestroyMenu, W.BOOL, W.HMENU)
_sig(user32.GetCursorPos, W.BOOL, ctypes.POINTER(W.POINT))
_sig(user32.SetForegroundWindow, W.BOOL, W.HWND)
_sig(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
_sig(user32.CreateIconFromResourceEx, W.HICON, ctypes.c_void_p, W.DWORD, W.BOOL, W.DWORD, ctypes.c_int, ctypes.c_int, W.UINT)
_sig(user32.DestroyIcon, W.BOOL, W.HICON)
_sig(user32.FindWindowExW, W.HWND, W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR)
_sig(user32.SendMessageTimeoutW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, ctypes.POINTER(ctypes.c_size_t))
_sig(user32.SetTimer, ctypes.c_size_t, W.HWND, ctypes.c_size_t, W.UINT, W.LPVOID)
_sig(shell32.SHGetPropertyStoreForWindow, ctypes.c_long, W.HWND, ctypes.c_void_p, ctypes.c_void_p)
_sig(shell32.Shell_NotifyIconW, W.BOOL, W.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
_sig(kernel32.GetModuleHandleW, W.HMODULE, W.LPCWSTR)


def dpi_aware() -> None:
    """Crisp icon and menu on scaled displays (125 %, 150 %...)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def make_icon(size: int, recording: bool = False):
    """The logo, drawn at exactly this many pixels, as a Windows icon (DestroyIcon it when done)."""
    data = icon.dib(size, recording)
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    return user32.CreateIconFromResourceEx(buf, len(data), True, 0x00030000, size, size, 0)


def _ask(hwnd, msg, wparam, lparam=0) -> int:
    """SendMessage that gives up on a window that does not answer."""
    result = ctypes.c_size_t()
    ok = user32.SendMessageTimeoutW(hwnd, msg, wparam, lparam, 0x2, 500, ctypes.byref(result))   # SMTO_ABORTIFHUNG
    return result.value if ok else 0


def _window_property(store, pid: int, text: str = None):
    """One of the taskbar's settings of a window (System.AppUserModel.*): set it to text, or without text read it."""
    from .procaudio import GUID, _call, _guid

    class Key(ctypes.Structure):
        _fields_ = [("set", GUID), ("pid", W.DWORD)]

    class Value(ctypes.Structure):          # PROPVARIANT, as far as text goes
        _fields_ = [("vt", W.WORD), ("reserved", W.WORD * 3), ("text", ctypes.c_void_p), ("rest", ctypes.c_void_p)]
    key, value = Key(_guid("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), pid), Value()
    pointers = (ctypes.POINTER(Key), ctypes.byref(key)), (ctypes.POINTER(Value), ctypes.byref(value))
    if text is None:
        _call(store, 5, *pointers)                                          # GetValue
        got = ctypes.wstring_at(value.text) if value.vt == 31 else None      # VT_LPWSTR
        ctypes.WinDLL("ole32").PropVariantClear(ctypes.byref(value))
        return got
    buffer = ctypes.create_unicode_buffer(text)
    value.vt, value.text = 31, ctypes.cast(buffer, ctypes.c_void_p)
    return _call(store, 6, *pointers)                                       # SetValue


class WindowIcon:
    """The icons of Voidrec's window. Edge gives it a 16 and a 32 px one; the taskbar shows 24 px (at 100 % scaling), and
    32 squeezed into 24 is blurry. But the old-style Alt+Tab shows 32, so one window icon cannot suit both:
    the window gets the logo at 16 and 32 px, and the taskbar is pointed at an .ico file with every size, to take its own."""
    APP_ID = "Voidrec.Window"       # the window's taskbar group; the settings below only count with an id of our own
    SIZES = tuple(sorted(icon.ICO_SIZES + (30, 36)))      # 30, 36: the taskbar at 125 % and 150 %

    def __init__(self):
        self._icons = {}
        self._file = None
        self._com = False
        self._said = set()

    def apply(self) -> None:
        """Every open Voidrec window; cheap when there is nothing to do (Edge or a restart can lose the icons)."""
        hwnd = None
        while True:
            hwnd = user32.FindWindowExW(None, hwnd, "Chrome_WidgetWin_1", winsys.PAGE_TITLE)
            if not hwnd:
                return
            self.give(hwnd)

    def give(self, hwnd) -> None:
        try:
            dpi = user32.GetDpiForWindow(hwnd) or 96
        except AttributeError:          # before Windows 10 1607
            dpi = 96
        for which, size in ((0, round(16 * dpi / 96)), (1, round(32 * dpi / 96))):     # ICON_SMALL, ICON_BIG (Alt+Tab)
            if (which, size) not in self._icons:
                self._icons[which, size] = make_icon(size)
            mine = self._icons[which, size]
            if mine and _ask(hwnd, WM_GETICON, which) != mine:
                _ask(hwnd, WM_SETICON, which, mine)
        try:
            self._taskbar(hwnd)
        except Exception as e:
            self._say(f"Could not give the taskbar its icon ({e}); it may look blurry there.")

    def icon_file(self):
        """The .ico the taskbar reads. Its name changes with the logo: Windows remembers icons by file name."""
        if self._file is None:
            name = f"window-{zlib.crc32(icon.png(32)):08x}.ico"
            icon.write_ico(DATA / "cache" / name, self.SIZES)
            self._file = DATA / "cache" / name
        return self._file

    def _taskbar(self, hwnd) -> None:
        from .procaudio import _check, _guid, _release
        if not self._com:
            ctypes.WinDLL("ole32").CoInitializeEx(None, 2)
            self._com = True
        store = ctypes.c_void_p()
        _check(shell32.SHGetPropertyStoreForWindow(W.HWND(hwnd), ctypes.byref(_guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")),
                                                   ctypes.byref(store)), "the window's settings")
        try:
            wanted = f"{self.icon_file()},0"
            if _window_property(store, 5) == self.APP_ID and _window_property(store, 3) == wanted:
                return
            # relaunch command (2) and name (4): what pinning the button to the taskbar would start; icon (3); id (5),
            # last: the taskbar reads the others when the id changes
            for pid, text in ((2, subprocess.list2cmdline(winsys.launch_command())), (4, winsys.PAGE_TITLE), (3, wanted),
                              (5, self.APP_ID)):
                _check(_window_property(store, pid, text), "a window setting")
            self._say(f"Gave Voidrec's window its taskbar icon (screen scaling {round((user32.GetDpiForWindow(hwnd) or 96) / .96)} %).")
        finally:
            _release(store)

    def _say(self, text: str) -> None:
        if text not in self._said:
            self._said.add(text)
            log(text)

    def close(self) -> None:
        for h in self._icons.values():
            user32.DestroyIcon(h)
        self._icons = {}


class MenuItem:
    def __init__(self, text, action=None, checked=False, enabled=True, default=False):
        self.text, self.action, self.checked, self.enabled, self.default = text, action, checked, enabled, default


SEPARATOR = None


class Tray:
    """menu: a function returning a list of MenuItem / SEPARATOR (built fresh each time the menu opens).
    on_click: what a left-click on the icon does; on_notice_click: what clicking a notification does (the same if not
    given). on_end_session: Windows is shutting down."""

    def __init__(self, tooltip, menu, on_click, on_end_session=None, on_notice_click=None):
        self.tooltip = tooltip
        self.recording = False
        self.menu = menu
        self.on_click = on_click
        self.on_notice_click = on_notice_click or on_click
        self.on_end_session = on_end_session
        self.hwnd = None
        self._queue = []
        self._qlock = threading.Lock()
        self._icons = {}
        self._window_icon = WindowIcon()
        self._proc = WNDPROC(self._wndproc)      # keep a reference: Windows calls it
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self.ready = threading.Event()

    # ---------------------------------------------------------------- from any thread

    def call(self, fn) -> None:
        """Run fn() on the tray's thread."""
        with self._qlock:
            self._queue.append(fn)
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_WAKE, 0, 0)

    def update(self, tooltip=None, recording=None) -> None:
        def do():
            if tooltip is not None:
                self.tooltip = tooltip
            if recording is not None:
                self.recording = recording
            self._notify_icon(NIM_MODIFY)
        self.call(do)

    def notify(self, title, text, warning=False) -> None:
        self.call(lambda: self._balloon(title, text, warning))

    def close(self) -> None:
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    # ---------------------------------------------------------------- the tray's own thread

    def run(self) -> None:
        """Create the icon and handle its messages until close()."""
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = "voidrecTray"
        user32.RegisterClassW(ctypes.byref(wc))   # fails harmlessly if already registered in this process
        # a hidden top-level window (not message-only: those miss "Windows is shutting down" and "Explorer restarted")
        self.hwnd = user32.CreateWindowExW(0, "voidrecTray", "Voidrec", 0, 0, 0, 0, 0, None, None, hinst, None)
        if not self.hwnd:
            raise OSError(f"could not create the tray window ({ctypes.get_last_error()})")
        self._notify_icon(NIM_ADD)
        self.ready.set()
        user32.SetTimer(self.hwnd, 1, 1000, None)     # the viewer window's taskbar icon
        self._drain()
        msg = W.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        for h in self._icons.values():
            user32.DestroyIcon(h)
        self._window_icon.close()

    def _hicon(self):
        size = user32.GetSystemMetrics(SM_CXSMICON) or 16
        key = (size, self.recording)
        if key not in self._icons:
            self._icons[key] = make_icon(size, self.recording)
        return self._icons[key]

    def _nid(self, flags):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = flags
        return nid

    def _notify_icon(self, op) -> None:
        nid = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP)
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self._hicon()
        nid.szTip = self.tooltip[:127]
        shell32.Shell_NotifyIconW(op, ctypes.byref(nid))

    def _balloon(self, title, text, warning) -> None:
        nid = self._nid(NIF_INFO)
        nid.szInfoTitle = title[:63]
        nid.szInfo = text[:255]
        nid.dwInfoFlags = NIIF_WARNING if warning else NIIF_INFO
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def _drain(self) -> None:
        with self._qlock:
            todo, self._queue = self._queue, []
        for fn in todo:
            try:
                fn()
            except Exception:
                pass

    def _show_menu(self) -> None:
        items = self.menu()
        h = user32.CreatePopupMenu()
        actions = {}
        for i, it in enumerate(items, start=1):
            if it is SEPARATOR:
                user32.AppendMenuW(h, MF_SEPARATOR, 0, None)
                continue
            flags = MF_STRING | (MF_CHECKED if it.checked else 0) | (0 if it.enabled and it.action else MF_GRAYED)
            user32.AppendMenuW(h, flags, i, it.text)
            if it.default:
                user32.SetMenuDefaultItem(h, i, False)
            actions[i] = it.action
        pt = W.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)     # otherwise the menu does not close when you click elsewhere
        cmd = user32.TrackPopupMenu(h, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(h)
        if cmd and actions.get(cmd):
            actions[cmd]()

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                ev = lparam & 0xFFFF
                if ev == WM_LBUTTONUP:
                    self.on_click()
                elif ev == NIN_BALLOONUSERCLICK:
                    self.on_notice_click()
                elif ev in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._show_menu()
                return 0
            if msg == WM_TIMER:
                self._window_icon.apply()
                return 0
            if msg == WM_WAKE:
                self._drain()
                return 0
            if msg == self._taskbar_created:        # Explorer restarted: the icon must be added again
                self._notify_icon(NIM_ADD)
                return 0
            if msg == WM_QUERYENDSESSION:
                return 1
            if msg == WM_ENDSESSION:
                if wparam and self.on_end_session:
                    self.on_end_session()
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(0)))
                user32.PostQuitMessage(0)
                return 0
        except Exception:
            pass
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
