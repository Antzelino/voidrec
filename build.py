"""Builds the portable Voidrec: one file, dist/voidrec.exe, with its own Python, packages, ffmpeg and web viewer inside.

    py build.py                  build dist/voidrec.exe
    py build.py --ffmpeg PATH    use this ffmpeg.exe (default: build/ffmpeg/ffmpeg.exe, the slim one made by
                                 tools/ffmpeg-build, else the big one of the imageio-ffmpeg package)

Needs only what Voidrec needs (requirements.txt) plus PyInstaller (requirements-build.txt, installed here when missing).
The exe runs on any Windows 10/11 PC with nothing else installed and can be kept in any folder. Its settings, cache and log
are in the Voidrec folder in %LOCALAPPDATA% (the same as for a normal checkout), the games in the Videos folder unless you
pick another one. Nothing else is installed or written, except what Voidrec does by design: the start-up entry.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
STAGE = BUILD / "stage"
DIST = HERE / "dist"
NAME = "voidrec"

# Standard-library parts Voidrec never uses (the less is inside, the smaller and the quicker to start).
EXCLUDE = ["tkinter", "unittest", "pydoc", "doctest", "test", "idlelib", "turtle", "lib2to3", "ensurepip", "venv",
           "setuptools", "pkg_resources", "distutils", "pip", "wheel", "sqlite3", "curses", "numpy", "playwright",
           "imageio_ffmpeg"]    # (its ffmpeg is added as ffmpeg.exe below, so the package itself is not needed)


def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("Installing PyInstaller (the tool that packs Voidrec into one file)...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(HERE / "requirements-build.txt")])


SLIM_FFMPEG = BUILD / "ffmpeg" / "ffmpeg.exe"     # made by tools/ffmpeg-build (about 11 MB)


def bundled_ffmpeg() -> Path:
    """Our own slim ffmpeg when it has been built (see tools/ffmpeg-build/README.md), else the big one of imageio-ffmpeg."""
    if SLIM_FFMPEG.is_file():
        return SLIM_FFMPEG
    print("Note: the slim ffmpeg (tools/ffmpeg-build) has not been built; using the full one (+90 MB).")
    import imageio_ffmpeg
    return Path(imageio_ffmpeg.get_ffmpeg_exe())


def unlisted_packages() -> list[str]:
    """Packages that ended up in the exe but are not in voidrec/licenses.py (so their license would be missing)."""
    from importlib.metadata import packages_distributions
    from voidrec.licenses import PACKAGES
    inside = {m.split(".")[0] for m in re.findall(r"\('([\w.]+)',", (BUILD / "work" / NAME / "PYZ-00.toc").read_text(encoding="utf-8"))}
    if "flask" not in inside:
        raise RuntimeError("could not read what PyInstaller put into the exe")
    owners = packages_distributions()
    return sorted({d for m in inside for d in owners.get(m, ())} - set(PACKAGES))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ffmpeg", help="the ffmpeg.exe to put inside")
    args = ap.parse_args(argv)
    ensure_pyinstaller()
    sys.path.insert(0, str(HERE))
    from voidrec.icon import write_ico

    ffmpeg = Path(args.ffmpeg) if args.ffmpeg else bundled_ffmpeg()
    if not ffmpeg.is_file():
        print(f"ffmpeg not found: {ffmpeg}")
        return 1
    shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir(parents=True)
    shutil.copy2(ffmpeg, STAGE / "ffmpeg.exe")
    write_ico(STAGE / "voidrec.ico")
    # tells voidrec.exe which Temp folders are its own leftovers
    built = time.strftime("%Y-%m-%d %H:%M")
    (STAGE / "voidrec.marker").write_text(f"Voidrec built {built}")
    # the version it shows in Settings and writes in its log (voidrec/version.py): its users have no git to ask
    from voidrec.version import from_git
    try:
        ver = from_git()
    except Exception as e:
        print(f"Note: git could not say the version ({e}); the exe will say 'unknown'.")
        ver = {"version": None}
    (STAGE / "version.json").write_text(json.dumps({**ver, "built": built}))

    from voidrec.licenses import PACKAGES_FILE, packages
    (STAGE / PACKAGES_FILE).write_text(json.dumps(packages()), encoding="utf-8")

    sep = ";"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--noconsole",
           "--name", NAME, "--icon", str(STAGE / "voidrec.ico"),
           "--distpath", str(DIST), "--workpath", str(BUILD / "work"), "--specpath", str(BUILD),
           "--add-data", f"{HERE / 'web'}{sep}web",
           "--add-binary", f"{STAGE / 'ffmpeg.exe'}{sep}.",
           "--add-data", f"{HERE / 'LICENSE'}{sep}.",            # (the licenses travel with the exe: Settings > Licenses)
           "--add-data", f"{HERE / 'THIRD-PARTY.txt'}{sep}.",
           "--add-data", f"{HERE / 'THIRD-PARTY-PYTHON.txt'}{sep}.",
           "--add-data", f"{STAGE / PACKAGES_FILE}{sep}.",
           "--add-data", f"{STAGE / 'voidrec.marker'}{sep}.",
           "--add-data", f"{STAGE / 'version.json'}{sep}.",
           *[a for m in EXCLUDE for a in ("--exclude-module", m)],
           str(HERE / "app.pyw")]
    print("Building dist/voidrec.exe (a minute or two)...")
    if subprocess.call(cmd, cwd=str(HERE)) != 0:
        print("The build failed (see above).")
        return 1
    exe = DIST / f"{NAME}.exe"
    if missing := unlisted_packages():
        exe.unlink()
        print(f"Not built: {', '.join(missing)} is inside but its license is not. Add it to PACKAGES in voidrec/licenses.py.")
        return 1
    print(f"\nDone: {exe}, version {ver.get('version') or 'unknown'}  ({exe.stat().st_size / 1e6:.1f} MB; ffmpeg inside is "
          f"{ffmpeg.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
