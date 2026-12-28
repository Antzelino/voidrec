"""The licenses of the Python packages inside voidrec.exe, for Settings > Licenses.

Taken from the packages themselves (pip puts each one's license files beside it), so an updated package brings its own along:
build.py writes them into the exe, and Voidrec run from source reads them where they are. Voidrec's own license, ffmpeg's and
Python's are fixed texts: LICENSE, THIRD-PARTY.txt and THIRD-PARTY-PYTHON.txt.
"""
from __future__ import annotations

import importlib.metadata as metadata
import re

from .config import BUNDLE, FROZEN

# What ends up in the exe: requirements.txt and what those need. build.py stops when the exe holds a package not named here.
PACKAGES = ("blinker", "certifi", "charset-normalizer", "click", "Flask", "idna", "itsdangerous", "Jinja2", "MarkupSafe",
            "psutil", "requests", "urllib3", "Werkzeug")
PACKAGES_FILE = "THIRD-PARTY-PACKAGES.txt"       # (only in the exe)
_LICENSE_FILE = re.compile(r"\.dist-info/(licenses/)?(LICEN[CS]E|COPYING|NOTICE)[^/]*$", re.I)


def packages_text() -> str:
    """Every package's name, version, where its source code is, and its license in full."""
    head = "PYTHON PACKAGES"
    parts = [f"{head}\n{'=' * len(head)}"]
    for name in PACKAGES:
        dist = metadata.distribution(name)
        files = [f for f in dist.files or () if _LICENSE_FILE.search(f.as_posix())]
        if not files:
            raise RuntimeError(f"the package {name} {dist.version} has no license file")
        title = f"{name} {dist.version}"
        texts = [f.locate().read_text(encoding="utf-8").strip("\n") for f in files]
        parts.append("\n\n".join([f"{title}\n{'-' * len(title)}\nhttps://pypi.org/project/{name}/{dist.version}/", *texts]))
    return "\n\n\n".join(parts) + "\n"


def text() -> str:
    """All of it, as Settings > Licenses shows it."""
    parts = [(BUNDLE / name).read_text(encoding="utf-8") for name in ("THIRD-PARTY.txt", "LICENSE", "THIRD-PARTY-PYTHON.txt")]
    parts.append((BUNDLE / PACKAGES_FILE).read_text(encoding="utf-8") if FROZEN else packages_text())
    return "\n\n".join(parts)
