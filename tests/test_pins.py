"""The shortcuts Windows makes of Voidrec's window (pinned to the taskbar, or left over from that): Windows gives the taskbar
button the shortcut's icon, so one whose icon file is gone made the button a blank page (Dec 2026). The real app starts beside such
a leftover, in a folder of the test's own, and must put it right. What the shortcuts say is read by Windows Script Host, not by
Voidrec's own code, and Windows itself draws their icons, in memory: a blank page before, the logo after. No window, no mouse."""
import ctypes
import json
import os
import shutil
import subprocess
import sys
from ctypes import wintypes as W
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apphelp import ENV, PROJ, app_up, cleanup, ok, setup, start, wait
from common import SLOT, WORK

setup()
PINNED = WORK / f"pinned{SLOT}"
INSTALL = WORK / f"pinned-install{SLOT}"
ENV.update({"VOIDREC_TEST_PINNED": str(PINNED), "VOIDREC_INSTALL_DIR": str(INSTALL)})
os.environ.update({"VOIDREC_TEST_PINNED": str(PINNED), "VOIDREC_INSTALL_DIR": str(INSTALL)})
for d in (PINNED, INSTALL):
    shutil.rmtree(d, ignore_errors=True)
IMPLICIT = PINNED / "ImplicitAppShortcuts"
GONE = PROJ / "cache" / "window-fcc4af89.ico"
OLD = PROJ / "cache" / "icon-00000000.ico"          # an older drawing's file that is still there


def shell(script, **env):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       env={**os.environ, **env}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode or r.stderr.strip():
        raise RuntimeError(r.stderr)
    return r.stdout


# (Windows' own ways to write the shortcuts and their ids: nothing of Voidrec's, so that this also runs against older versions)
MAKE = r"""
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices; using System.Runtime.InteropServices.ComTypes;
public class Ids {
  [StructLayout(LayoutKind.Sequential, Pack=4)] public struct Key { public Guid set; public int pid; }
  [StructLayout(LayoutKind.Sequential)] public struct Value { public ushort vt, a, b, c; public IntPtr text, rest; }
  [ComImport, Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface Store { void GetCount(out uint n); void GetAt(uint i, out Key k); void GetValue(ref Key k, out Value v);
                    void SetValue(ref Key k, ref Value v); void Commit(); }
  [ComImport, Guid("00021401-0000-0000-c000-000000000046")] class ShellLink { }
  public static void Set(string file, string id) {
    var link = new ShellLink(); ((IPersistFile)link).Load(file, 2);
    var key = new Key { set = new Guid("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), pid = 5 };
    var value = new Value { vt = 31, text = Marshal.StringToCoTaskMemUni(id) };
    ((Store)link).SetValue(ref key, ref value); ((Store)link).Commit(); ((IPersistFile)link).Save(file, true);
  }
}
'@
$sh = New-Object -ComObject WScript.Shell
foreach ($x in ($env:LINKS | ConvertFrom-Json)) {
  New-Item -ItemType Directory -Force (Split-Path $x.file) | Out-Null
  $l = $sh.CreateShortcut($x.file); $l.TargetPath = $x.target; $l.Arguments = $x.args; $l.IconLocation = $x.icon; $l.Save()
  if ($x.id) { [Ids]::Set($x.file, $x.id) }
}"""
READ = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$sh = New-Object -ComObject WScript.Shell; $app = New-Object -ComObject Shell.Application
$all = @(Get-ChildItem $env:PINNED -Recurse -Filter *.lnk | ForEach-Object { $l = $sh.CreateShortcut($_.FullName)
  @{ file = $_.FullName; target = $l.TargetPath; args = $l.Arguments; icon = $l.IconLocation; folder = $l.WorkingDirectory
     id = $app.Namespace($_.DirectoryName).ParseName($_.Name).ExtendedProperty('System.AppUserModel.ID') } })
ConvertTo-Json -Compress $all"""


def make(*links):
    shell(MAKE, LINKS=json.dumps([dict(zip(("file", "target", "args", "icon", "id"), map(str, x))) for x in links]))


def read() -> dict:
    return {Path(x["file"]): x for x in json.loads(shell(READ, PINNED=str(PINNED)) or "[]")}


class FileInfo(ctypes.Structure):       # SHFILEINFOW
    _fields_ = [("icon", W.HICON), ("index", ctypes.c_int), ("attributes", W.DWORD), ("name", W.WCHAR * 260), ("type", W.WCHAR * 80)]


def drawn(path) -> str:
    """What Windows draws for this shortcut: "logo", "blank page" or something else."""
    shell32, user32, gdi32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    gdi32.CreateCompatibleDC.restype = gdi32.CreateDIBSection.restype = gdi32.SelectObject.restype = W.HANDLE
    gdi32.CreateCompatibleDC.argtypes = gdi32.DeleteDC.argtypes = gdi32.DeleteObject.argtypes = [W.HANDLE]
    gdi32.CreateDIBSection.argtypes = [W.HANDLE, ctypes.c_void_p, W.UINT, ctypes.c_void_p, W.HANDLE, W.DWORD]
    gdi32.SelectObject.argtypes = [W.HANDLE, W.HANDLE]
    user32.DrawIconEx.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_int, W.HANDLE, ctypes.c_int, ctypes.c_int, W.UINT, W.HANDLE, W.UINT]
    user32.DestroyIcon.argtypes = [W.HANDLE]
    info, bits = FileInfo(), ctypes.c_void_p()
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    if not shell32.SHGetFileInfoW(str(path), 0, ctypes.byref(info), ctypes.sizeof(info), 0x100) or not info.icon:     # SHGFI_ICON: 32 px
        return "no icon"
    header = (ctypes.c_int * 10)(40, 32, -32, 1 | 32 << 16)          # BITMAPINFOHEADER: 32 x 32, 32 bits
    dc = gdi32.CreateCompatibleDC(None)
    picture = gdi32.CreateDIBSection(dc, header, 0, ctypes.byref(bits), None, 0)
    before = gdi32.SelectObject(dc, picture)
    user32.DrawIconEx(dc, 0, 0, info.icon, 32, 32, 0, None, 3)
    gdi32.GdiFlush()
    data = ctypes.string_at(bits, 32 * 32 * 4)
    gdi32.SelectObject(dc, before)
    gdi32.DeleteObject(picture)
    gdi32.DeleteDC(dc)
    user32.DestroyIcon(info.icon)
    points = [data[i:i + 3] for i in range(0, len(data), 4)]         # blue, green, red
    gold, white = sum(p[2] > 150 and p[2] - p[0] > 60 for p in points), sum(min(p) > 225 for p in points)
    return "logo" if gold > 100 else "blank page" if white > 250 else f"something else ({gold} gold, {white} white)"


def same(a, b) -> bool:
    return os.path.normcase(str(a)) == os.path.normcase(str(b))


left, pinned = IMPLICIT / "1bc3600741c1965d" / "Voidrec.lnk", PINNED / "TaskBar" / "Voidrec.lnk"
others = [IMPLICIT / "21df026ca64b6b37" / "Other.lnk", PINNED / "TaskBar" / "Voidrec (2).lnk", PINNED / "TaskBar" / "Voidrec.Windows.lnk"]
notepad = Path(os.environ["SystemRoot"]) / "notepad.exe"
OLD.parent.mkdir(parents=True, exist_ok=True)
OLD.write_bytes(b"an older drawing")
make((left, r"C:\nowhere\dist\voidrec.exe", "", f"{GONE},0", "Voidrec.Window"),
     (pinned, notepad, "--old", f"{OLD},0", "Voidrec.Window"),
     (others[0], notepad, "", r"C:\nowhere\gone.ico,0", "Other.Program"),
     (others[1], notepad, "", r"C:\nowhere\gone.ico,0", ""),                    # Voidrec by name only
     (others[2], notepad, "", r"C:\nowhere\gone.ico,0", "Voidrec.Window.Not"))  # an id that only begins like ours
before = [f.read_bytes() for f in others]
links = read()
ok(links[left]["id"] == "Voidrec.Window" and links[left]["icon"] == f"{GONE},0" and not GONE.exists(),
   "there is a leftover shortcut with the window's id, whose icon file is gone")
seen = drawn(left)
ok(seen == "blank page", f"Windows draws it as a blank page ({seen})")

start("--supervise")
try:
    app_up()

    def right():
        now = read()
        return now if all(Path(now[f]["icon"].rsplit(",", 1)[0]).is_file() and "app.pyw" in now[f]["args"] for f in (left, pinned)) else None
    links = wait(right, 40, "the shortcuts to have an icon that is there, and to start this Voidrec")
    for f, what in ((left, "the leftover"), (pinned, "a pinned Voidrec")):
        icon = Path(links[f]["icon"].rsplit(",", 1)[0])
        ok(icon.name.startswith("icon-") and icon.read_bytes()[:4] == b"\0\0\1\0" and links[f]["id"] == "Voidrec.Window",
           f"{what} has today's icon and still the window's id: {links[f]['icon']}")
        ok(Path(links[f]["target"]).name.lower().startswith("py") and same(links[f]["folder"], Path(links[f]["target"]).parent)
           and b"window-fcc4af89" not in f.read_bytes() and "window-fcc4af89".encode("utf-16-le") not in f.read_bytes(),
           f"{what} starts Voidrec, and nothing of the old icon is left in it: {links[f]['target']} {links[f]['args']}")
    seen = [drawn(f) for f in (left, pinned)]
    ok(seen == ["logo", "logo"], f"Windows draws both with the logo now ({seen})")
    ok([f.read_bytes() for f in others] == before, "shortcuts of other programs are not touched")
    ok(OLD.exists(), "the icon file of an older drawing stays (a shortcut may still name it)")
finally:
    cleanup()

# the rest without the app
sys.path.insert(0, str(PROJ))
from voidrec import icon, install, pins      # noqa: E402
stamps = [f.stat().st_mtime_ns for f in (left, pinned)]
pins.tend()
ok([f.stat().st_mtime_ns for f in (left, pinned)] == stamps, "a shortcut that is right is left alone")

# a later version draws the icon differently
first = icon.file()
icon.GOLD, icon._cache = (0x10, 0xaa, 0x6e), {}
ok(icon.file() != first and first.is_file(), "a new drawing gets a file of its own, and the one before it stays")
pins.tend()
links = read()
ok(all(same(links[f]["icon"], f"{icon.file()},0") for f in (left, pinned)), "the shortcuts follow the new drawing")

# a copy that runs beside an installed one
INSTALL.mkdir()
exe = INSTALL / "voidrec.exe"
exe.write_bytes(b"MZ")
pins.tend()
links = read()
ok(all(same(links[f]["target"], exe) and links[f]["args"] == "" for f in (left, pinned)), "with an installed Voidrec, that is the one they start")
ok(install.start_command() == [str(exe)], "and pinning the window now would start it too")

pins.forget()
ok(not left.exists() and not left.parent.exists() and not pinned.exists(), "uninstalling removes them")
ok([f.read_bytes() for f in others] == before, "and still nothing of other programs")
os.environ.pop("VOIDREC_TEST_PINNED")
ok(pins._folder() is None, "without a folder of its own, a test never looks at the user's shortcuts")
for d in (PINNED, INSTALL):
    shutil.rmtree(d, ignore_errors=True)
print("PINS TESTS OK")
