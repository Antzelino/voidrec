"""Voidrec was called lolrec until December 2026. What an earlier install left on a PC is carried over: the data folder
(settings, the list of games, the log) and the Windows start-up entry. The games folder is left where it is: config.json
says where it is. Standard library only (the launcher uses it before the packages are installed)."""
from __future__ import annotations

import os
from pathlib import Path

from .config import DATA

OLD = "lolrec"


def old_data_dir() -> Path:
    return DATA.with_name(OLD)


def adopt_data() -> str:
    """Give lolrec's data folder its new name, once. "" = done or nothing to do; else why it could not be done (then
    Voidrec must not start: it would begin with an empty folder beside the old one, and the games would seem gone)."""
    if os.environ.get("VOIDREC_DATA"):       # a folder picked by hand (the tests): nothing of ours to move
        return ""
    old = old_data_dir()
    if not (old / "config.json").is_file() or (DATA / "config.json").is_file():
        return ""
    from .launcher import FileLock
    lock = FileLock(old / "cache" / "lolrec.lock")     # held while the old program runs
    if not lock.acquire():
        return ("lolrec (the old name of Voidrec) is still running.\n\nRight-click its icon in the taskbar corner, "
                "choose \"Quit lolrec\", then start Voidrec again.")
    lock.release()
    try:
        if DATA.is_dir():
            DATA.rmdir()         # only an empty one goes: anything else in it makes this fail
        os.rename(old, DATA)
    except OSError as e:
        return (f"Voidrec could not take over lolrec's settings and games list ({e.strerror or e}).\n\n"
                f"Close any lolrec window and start Voidrec again. The folder: {old}")
    try:     # the log goes on under the new name
        os.replace(DATA / "logs" / "lolrec.log", DATA / "logs" / "voidrec.log")
    except OSError:
        pass
    return ""
