"""Voidrec's "Copy file" for real, on a clipboard that nobody else uses: every "window station" of Windows has its own, and a
process can make one for itself. (The owner's clipboard is never touched.) A program of its own, because it cannot go back.

    py own_clipboard.py <file> <file> ...     copies each, and prints (JSON) the files another program would then get"""
import ctypes
import json
import sys
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from voidrec import clips                    # noqa: E402

user32, shell32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("shell32")
user32.CreateWindowStationW.restype = user32.CreateDesktopW.restype = user32.GetClipboardData.restype = wintypes.HANDLE
user32.CreateWindowStationW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
user32.SetProcessWindowStation.argtypes = user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]


def on_it() -> list:
    user32.OpenClipboard(None)
    drop, name = user32.GetClipboardData(15), ctypes.create_unicode_buffer(600)       # CF_HDROP: a list of files
    out = []
    for i in range(shell32.DragQueryFileW(drop, 0xFFFFFFFF, None, 0)):
        shell32.DragQueryFileW(drop, i, name, 600)
        out.append(name.value)
    user32.CloseClipboard()
    return out


station = user32.CreateWindowStationW(None, 0, 0x37F, None)                            # (WINSTA_ALL_ACCESS)
if not station or not user32.SetProcessWindowStation(station):
    raise SystemExit(f"no window station of our own (error {ctypes.get_last_error()})")     # (never go on: this would be the owner's clipboard)
if not user32.SetThreadDesktop(user32.CreateDesktopW("clipboard", None, None, 0, 0x10000000, None)):
    raise SystemExit(f"no desktop of our own (error {ctypes.get_last_error()})")
found = []
for path in sys.argv[1:]:
    clips._set_clipboard_file(path)
    found.append(on_it())
sys.stdout.reconfigure(encoding="utf-8")
print(json.dumps(found))
