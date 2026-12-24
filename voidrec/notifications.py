"""Windows' notifications ("Game saved", problems), with plain Windows API calls - no extra packages.

They are the kind Windows 10 and 11 have for programs: one pops up for a few seconds, then waits in Windows' notification
panel for up to three days. When it is clicked, in either place, Windows calls Voidrec (through COM) and lets it bring its
window to the front, which it otherwise refuses a program in the background. If Voidrec is not running then, Windows starts
it first. (The older kind, a "balloon" of the tray icon, has none of this: a click in the panel is not passed on at all, and
after one on the pop-up Windows keeps Voidrec's window back. tray.py still has it, for when this kind does not work.)

Windows knows Voidrec from the registry, HKEY_CURRENT_USER\\Software\\Classes. Every start writes it, forget() removes it:
    AppUserModelId\\Voidrec         the name and icon on the notifications, and the class to call when one is clicked
    CLSID\\{...}\\LocalServer32      how to start Voidrec for that call"""
from __future__ import annotations

import ctypes
import html
import queue
import threading
from ctypes import POINTER, WINFUNCTYPE, byref, c_int, c_long, c_ulong, c_void_p, c_wchar_p, wintypes

from . import icon, install, winsys
from .procaudio import E_NOINTERFACE, GUID, S_OK, IID_IUnknown, _call, _check, _guid, _release, _same
from .util import log, short_error, test_desktop

APP_ID = "Voidrec"
CLASS_ID = "{C7AA2541-32B1-44EA-A312-5CF148862B31}"      # made up for Voidrec: the class Windows calls after a click
CLASSES = r"Software\Classes"
SETTINGS = r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"      # (Windows' own: what the user set per program)
WARNING = "\u26a0\ufe0f "       # the yellow triangle before the title of a problem

IID_IClassFactory = _guid("00000001-0000-0000-c000-000000000046")
IID_INotificationActivationCallback = _guid("53e31837-6600-4a81-9395-75cffe746f94")
IXmlDocument, IXmlDocumentIO = "f7f3a506-1e87-42d6-bcfb-b8c809fa5494", "6cd0e74e-ee65-4489-9ebf-ca43e87ba637"
IToastNotificationFactory = "04124b20-82c6-4229-b109-fd9ed4662b53"
IToastNotificationManagerStatics = "50ac103f-d235-4598-bbef-98fe4d1a3ad4"
IToastNotificationManagerStatics2 = "7ab93c52-0e48-4750-ba9d-1a4113981847"
_XML, _TOAST = "Windows.Data.Xml.Dom.XmlDocument", "Windows.UI.Notifications.ToastNotification"
_MANAGER = "Windows.UI.Notifications.ToastNotificationManager"
SWITCHED_OFF = {1: "for Voidrec", 2: "for all programs", 3: "by a policy of this PC"}      # NotificationSetting

combase, ole32 = ctypes.WinDLL("combase"), ctypes.WinDLL("ole32")
combase.WindowsCreateString.argtypes = [c_wchar_p, c_ulong, POINTER(c_void_p)]
combase.WindowsDeleteString.argtypes = [c_void_p]
combase.RoActivateInstance.argtypes = [c_void_p, POINTER(c_void_p)]
combase.RoGetActivationFactory.argtypes = [c_void_p, POINTER(GUID), POINTER(c_void_p)]
ole32.CoRegisterClassObject.argtypes = [POINTER(GUID), c_void_p, wintypes.DWORD, wintypes.DWORD, POINTER(wintypes.DWORD)]


class Notifications:
    """on_click(about) is called, on a thread of Windows', when a notification is clicked: `about` is what show() was given
    with it, maybe days ago. otherwise(title, text, warning) shows one that Windows did not take from us."""

    def __init__(self, on_click, otherwise):
        self._on_click, self._otherwise = on_click, otherwise
        self._waiting = queue.SimpleQueue()
        threading.Thread(target=self._serve, daemon=True, name="notifications").start()

    def show(self, title: str, text: str, warning: bool = False, about: str = "") -> None:
        """From any thread; returns at once."""
        self._waiting.put((title, text, warning, about))

    def _serve(self) -> None:
        ready = False
        try:
            self._answer()
            register()
            ready = True
        except Exception as e:
            log(f"Windows' newer kind of notification cannot be used ({short_error(e)}); showing the older kind.")
        while True:      # (the thread must stay for Windows' calls to arrive, each on a thread of its own)
            title, text, warning, about = self._waiting.get()
            try:
                if ready:
                    _show(title, text, warning, about)
                    continue
            except Exception as e:
                log(f"Windows did not take the notification ({short_error(e)}); showing it as the older kind.")
            self._otherwise(title, text, warning)

    def _answer(self) -> None:
        """From now on Windows' calls to CLASS_ID come here."""
        if _elevated():
            raise OSError("Voidrec runs as administrator: Windows cannot tell it about clicks")

        def clicked(this, app_id, about, typed, count):
            try:
                self._on_click(about or "")
            except Exception as e:
                log(f"A click on a notification failed ({short_error(e)}).")
            return S_OK

        def create(this, outer, wanted, out):
            return self._callback.query(None, wanted, out)
        self._callback = _Object(IID_INotificationActivationCallback, _ACTIVATE(clicked))
        self._factory = _Object(IID_IClassFactory, _CREATE(create), _LOCK(lambda this, on: S_OK))
        _check(combase.RoInitialize(1), "setting up COM")      # multithreaded: calls come in whatever this thread is doing
        _check(ole32.CoRegisterClassObject(byref(_guid(CLASS_ID)), self._factory.pointer, 4, 1, byref(wintypes.DWORD())),
               "listening for clicks")       # CLSCTX_LOCAL_SERVER, REGCLS_MULTIPLEUSE


# ------------------------------------------------------------------ what Windows has to know

def register() -> None:
    if test_desktop("notifications", "register"):
        return
    import winreg

    def put(key, **values):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, rf"{CLASSES}\{key}", 0, winreg.KEY_SET_VALUE) as k:
            for name, value in values.items():
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    put(rf"AppUserModelId\{APP_ID}", DisplayName="Voidrec", IconUri=str(icon.file()), CustomActivator=CLASS_ID)
    if not install.other_copy_installed():      # (beside an installed copy, it stays that one that is started)
        put(rf"CLSID\{CLASS_ID}\LocalServer32", **{"": winsys.autostart_command()})     # in the background: the call opens the window


def forget() -> None:
    """Uninstalling: the notifications still in the panel go, and what register() wrote."""
    if test_desktop("notifications", "forget"):
        return
    import winreg
    try:
        combase.RoInitialize(1)
        with _Borrowed() as w:
            history = w.get(w.factory(_MANAGER, IToastNotificationManagerStatics2), 6)
            _check(_call(history, 12, (c_void_p, w.text(APP_ID))), "clearing the notifications")      # ClearWithId
    except Exception as e:
        log(f"Voidrec's notifications could not be cleared ({short_error(e)}).")
    for key in (rf"{CLASSES}\AppUserModelId\{APP_ID}", rf"{CLASSES}\CLSID\{CLASS_ID}\LocalServer32", rf"{CLASSES}\CLSID\{CLASS_ID}",
                rf"{SETTINGS}\{APP_ID}"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass
        except OSError as e:
            log(f"Could not remove {key}: {e}")


def _elevated() -> bool:
    """Was this program started "as administrator"? Windows' desktop was not, and cannot call it then."""
    advapi32, kernel32 = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, c_int, c_void_p, wintypes.DWORD, POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    token, kind = wintypes.HANDLE(), c_int()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x8, byref(token)):      # TOKEN_QUERY
        return False
    advapi32.GetTokenInformation(token, 18, byref(kind), 4, byref(wintypes.DWORD()))        # TokenElevationType
    kernel32.CloseHandle(token)
    return kind.value == 2      # TokenElevationTypeFull


# ------------------------------------------------------------------ showing one

def _xml(title: str, text: str, warning: bool, about: str) -> str:
    """(No <image>: Windows 10 can get into a state in which it draws nothing at all of every third notification with a
    picture, and all of those without one: measured Dec 2026.)"""
    def safe(value):
        return html.escape("".join(c for c in value if c >= " " or c in "\t\n"))
    return (f'<toast launch="{safe(about)}"><visual><binding template="ToastGeneric"><text>{WARNING if warning else ""}{safe(title)}</text>'
            f"<text>{safe(text)}</text></binding></visual></toast>")


def _document(w: _Borrowed, xml: str):
    """The text of a notification as Windows wants it, read by Windows itself."""
    document = w.new(_XML)
    _check(_call(w.side(document, IXmlDocumentIO), 6, (c_void_p, w.text(xml))), "LoadXml")
    return w.side(document, IXmlDocument)


def _show(title: str, text: str, warning: bool, about: str) -> None:
    with _Borrowed() as w:
        toast = w.get(w.factory(_TOAST, IToastNotificationFactory), 6, (c_void_p, _document(w, _xml(title, text, warning, about))))
        notifier = w.get(w.factory(_MANAGER, IToastNotificationManagerStatics), 7, (c_void_p, w.text(APP_ID)))    # CreateToastNotifier
        _check(_call(notifier, 6, (c_void_p, toast)), "Show")       # (no error if notifications are switched off: Windows drops it)
        setting = c_int()
        _call(notifier, 8, (POINTER(c_int), byref(setting)))
        if setting.value:
            log(f"Notifications are switched off in Windows' settings ({SWITCHED_OFF.get(setting.value, setting.value)}).")


class _Borrowed:
    """What Windows lends for a moment (objects, texts); it all goes back when the `with` ends."""

    def __enter__(self):
        self._objects, self._texts = [], []
        return self

    def __exit__(self, *error):
        for obj in reversed(self._objects):
            _release(obj)
        for text in self._texts:
            combase.WindowsDeleteString(text)

    def text(self, value: str):
        got = c_void_p()
        _check(combase.WindowsCreateString(value, len(value.encode("utf-16-le", "surrogatepass")) // 2, byref(got)), "a text")
        self._texts.append(got)
        return got

    def new(self, name: str):
        got = c_void_p()
        return self._keep(combase.RoActivateInstance(self.text(name), byref(got)), got, name)

    def factory(self, name: str, interface: str):
        got = c_void_p()
        return self._keep(combase.RoGetActivationFactory(self.text(name), byref(_guid(interface)), byref(got)), got, name)

    def side(self, obj, interface: str):
        """The same object, seen through another of its interfaces."""
        return self.get(obj, 0, (POINTER(GUID), byref(_guid(interface))))      # QueryInterface

    def get(self, obj, index: int, *arguments):
        """The object that method number `index` of obj returns."""
        got = c_void_p()
        return self._keep(_call(obj, index, *arguments, (POINTER(c_void_p), byref(got))), got, f"method {index}")

    def _keep(self, hr: int, got, what: str):
        _check(hr, what)
        self._objects.append(got)
        return got


# ------------------------------------------------------------------ being called

_QUERY = WINFUNCTYPE(c_long, c_void_p, POINTER(GUID), POINTER(c_void_p))
_COUNT = WINFUNCTYPE(c_ulong, c_void_p)
_CREATE = WINFUNCTYPE(c_long, c_void_p, c_void_p, POINTER(GUID), POINTER(c_void_p))
_LOCK = WINFUNCTYPE(c_long, c_void_p, wintypes.BOOL)
_ACTIVATE = WINFUNCTYPE(c_long, c_void_p, c_wchar_p, c_wchar_p, c_void_p, c_ulong)


class _Object:
    """A COM object of our own: to whoever calls it, a pointer to a table of functions. It lives as long as Voidrec does,
    so nobody has to count who is using it."""

    def __init__(self, interface: GUID, *functions):
        self._interface = interface
        self._functions = (_QUERY(self.query), _COUNT(lambda this: 1), _COUNT(lambda this: 1), *functions)
        self._table = (c_void_p * len(self._functions))(*[ctypes.cast(f, c_void_p) for f in self._functions])
        self._object = c_void_p(ctypes.addressof(self._table))
        self.pointer = ctypes.addressof(self._object)

    def query(self, this, wanted, out) -> int:
        known = _same(wanted.contents, IID_IUnknown) or _same(wanted.contents, self._interface)
        out[0] = self.pointer if known else None
        return S_OK if known else E_NOINTERFACE
