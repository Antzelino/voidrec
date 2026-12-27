"""The shortcuts Windows itself makes of Voidrec's window: pinned to the taskbar, or left over from that.

"Pin to taskbar" on the button of Voidrec's window makes Windows write a Voidrec.lnk (in "User Pinned", see _folder()) with
the window's own id, and with the icon and the command the window had at that moment. Windows keeps the file after unpinning.
From then on the taskbar button of every window with that id gets the shortcut's icon, NOT the one the window asks for: when
the shortcut's icon file is gone, the button is a blank page, pinned or not (Dec 2026: icon.file() used to delete the file when
the drawing changed). So at every start Voidrec puts its own shortcuts right: today's icon, and the program that is to be
started (the installed one, if there is one). Only shortcuts that carry Voidrec's id are touched; others are not even opened.

Under the tests only the folder VOIDREC_TEST_PINNED names is looked at, never the user's."""
from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import byref, c_int, c_void_p, c_wchar_p, wintypes
from pathlib import Path

from . import icon, install
from .procaudio import GUID, _call, _check, _guid, _release
from .tray import WindowIcon, _window_property, ole32
from .util import log

APP_ID = WindowIcon.APP_ID
IID_IShellLinkW, IID_IPersistFile = _guid("000214f9-0000-0000-c000-000000000046"), _guid("0000010b-0000-0000-c000-000000000046")
IID_IPropertyStore = _guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")
IID_IShellItem = _guid("43826d1e-e718-42ee-bc55-a1e261c37bfe")
IID_IStartMenuPinnedList = _guid("4cd19ada-25a5-4a32-b3b7-347bee5be36b")
P_GUID, P_OUT = ctypes.POINTER(GUID), ctypes.POINTER(c_void_p)
SHCNE_DELETE, SHCNE_UPDATEITEM, SHCNF_PATHW, SHCNF_FLUSH = 0x4, 0x2000, 0x5, 0x1000


def _create(class_id: str, iid: GUID) -> c_void_p:
    out = c_void_p()
    _check(ole32.CoCreateInstance(byref(_guid(class_id)), None, 1, byref(iid), byref(out)), "asking Windows for its shortcuts")
    return out


class Link:
    """A .lnk file: Link(path) opens it, Link() is a new one."""

    def __init__(self, path=None):
        self._file = self._store = None
        self._link = _create("00021401-0000-0000-c000-000000000046", IID_IShellLinkW)
        try:
            self._file, self._store = self._ask(IID_IPersistFile), self._ask(IID_IPropertyStore)
            if path:
                _check(_call(self._file, 5, (c_wchar_p, str(path)), (wintypes.DWORD, 2)), "opening the shortcut")    # STGM_READWRITE
        except BaseException:
            self.close()
            raise

    def _ask(self, iid) -> c_void_p:
        out = c_void_p()
        _check(_call(self._link, 0, (P_GUID, byref(iid)), (P_OUT, byref(out))), "the shortcut")
        return out

    def _text(self, method, *more) -> str:
        buffer = ctypes.create_unicode_buffer(2048)
        _check(_call(self._link, method, (c_wchar_p, buffer), (c_int, 2048), *more), "reading the shortcut")
        return buffer.value

    @property
    def id(self):
        return _window_property(self._store, 5)

    @id.setter
    def id(self, text):
        _check(_window_property(self._store, 5, text), "the shortcut's id")
        _check(_call(self._store, 7), "the shortcut's id")           # Commit

    def read(self) -> tuple:
        """(program, arguments, folder it starts in, icon as "file,number")"""
        number = c_int()
        file = self._text(16, (ctypes.POINTER(c_int), byref(number)))
        return self._text(3, (c_void_p, None), (wintypes.DWORD, 4)), self._text(10), self._text(8), f"{file},{number.value}"      # SLGP_RAWPATH

    def write(self, program: str, arguments: str, folder: str, icon_at: str) -> None:
        file, number = icon_at.rsplit(",", 1)
        for method, *values in ((20, (c_wchar_p, program)), (11, (c_wchar_p, arguments)), (9, (c_wchar_p, folder)),
                                (17, (c_wchar_p, file), (c_int, int(number)))):
            _check(_call(self._link, method, *values), "changing the shortcut")

    def save(self, path) -> None:
        _check(_call(self._file, 6, (c_wchar_p, str(path)), (wintypes.BOOL, True)), "saving the shortcut")

    def close(self) -> None:
        for part in (self._store, self._file, self._link):
            _release(part)
        self._store = self._file = self._link = None


def _folder():
    if os.environ.get("VOIDREC_TEST_DESKTOP_LOG"):
        there = os.environ.get("VOIDREC_TEST_PINNED")
    else:
        there = os.environ.get("APPDATA") and os.path.join(os.environ["APPDATA"], r"Microsoft\Internet Explorer\Quick Launch\User Pinned")
    return Path(there) if there else None


def _ours():
    """Every shortcut there with Voidrec's own id, opened: (path, Link)."""
    folder = _folder()
    if not folder or not folder.is_dir():
        return
    for path in sorted(folder.rglob("*.lnk")):       # TaskBar\*.lnk and ImplicitAppShortcuts\<a number made of the id>\*.lnk
        link = None
        try:
            if APP_ID.encode("utf-16-le") in path.read_bytes():
                link = Link(path)
                if link.id == APP_ID:
                    yield path, link
        except OSError as e:
            log(f"The taskbar's shortcut {path} could not be dealt with: {e}")
        finally:
            if link:
                link.close()


def _tell_windows(event: int, path) -> None:
    ctypes.windll.shell32.SHChangeNotify(event, SHCNF_PATHW | SHCNF_FLUSH, c_wchar_p(str(path)), None)


def _with_com(work) -> None:
    ready = ole32.CoInitializeEx(None, 2)
    try:
        work()
    except Exception as e:      # (never worth stopping Voidrec for)
        log(f"Could not look after Voidrec's taskbar shortcuts: {e}")
    finally:
        if ready >= 0:
            ole32.CoUninitialize()


def tend() -> None:
    """At every start: give Voidrec's shortcuts today's icon and the right program, if they have not."""
    def work():
        for path, link in _ours():
            program, *arguments = install.start_command()
            wanted = program, subprocess.list2cmdline(arguments), str(Path(program).parent), f"{icon.file()},0"
            had = link.read()
            if tuple(map(os.path.normcase, had)) == tuple(map(os.path.normcase, wanted)):
                continue
            link.write(*wanted)
            link.save(path)
            _tell_windows(SHCNE_UPDATEITEM, path)
            log(f"Put Voidrec's taskbar shortcut right: {path} had the icon {had[3]} "
                f"({'there' if os.path.isfile(had[3].rsplit(',', 1)[0]) else 'gone'}) and started {had[0]} {had[1]}".rstrip() + ".")
    _with_com(work)


def forget() -> None:
    """Uninstalling: unpin Voidrec and remove its shortcuts."""
    def work():
        for path, _ in _ours():
            if not os.environ.get("VOIDREC_TEST_DESKTOP_LOG"):
                _unpin(path)
            path.unlink(missing_ok=True)
            _tell_windows(SHCNE_DELETE, path)
            if path.parent.parent.name == "ImplicitAppShortcuts":     # (a folder for this one shortcut)
                try:
                    path.parent.rmdir()
                except OSError:
                    pass
            log(f"Removed Voidrec's taskbar shortcut {path}.")
    _with_com(work)


def _unpin(path) -> None:
    """Without this, a pinned button would stay behind, starting nothing."""
    item, pinned = c_void_p(), None
    try:
        _check(ctypes.windll.shell32.SHCreateItemFromParsingName(c_wchar_p(str(path)), None, byref(IID_IShellItem), byref(item)),
               "finding the shortcut")
        pinned = _create("a2a9545d-a0c2-42b4-9708-a0b2badd77c8", IID_IStartMenuPinnedList)
        _check(_call(pinned, 3, (c_void_p, item)), "unpinning")         # RemoveFromList
    except OSError as e:
        log(f"Voidrec could not be unpinned from the taskbar: {e}")
    finally:
        _release(pinned)
        _release(item)
