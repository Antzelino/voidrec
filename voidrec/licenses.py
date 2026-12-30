"""The licenses of Voidrec and of what is inside voidrec.exe, for Settings > Licenses: one part for each program.

Those of the Python packages are taken from the packages themselves (pip puts each one's license files beside it), so an updated
package brings its own along: build.py writes them into the exe, and Voidrec run from source reads them where they are. Voidrec's
own license, ffmpeg's and Python's are fixed texts: LICENSE, THIRD-PARTY.txt and THIRD-PARTY-PYTHON.txt.
"""
from __future__ import annotations

import importlib.metadata as metadata
import json
import platform
import re

from . import version
from .config import BUNDLE, FROZEN

# What ends up in the exe: requirements.txt and what those need. build.py stops when the exe holds a package not named here.
PACKAGES = ("blinker", "certifi", "charset-normalizer", "click", "Flask", "idna", "itsdangerous", "Jinja2", "MarkupSafe",
            "psutil", "requests", "urllib3", "Werkzeug")
PACKAGES_FILE = "THIRD-PARTY-PACKAGES.json"      # (only in the exe)
THIRD_PARTY = {"FFmpeg": "GPL 3.0", "libvpl": "MIT"}      # the license of each part of THIRD-PARTY.txt, in short
_LICENSE_FILE = re.compile(r"\.dist-info/(licenses/)?(LICEN[CS]E|COPYING|NOTICE)[^/]*$", re.I)


def _part(name: str, version: str, license: str, text: str) -> dict:
    return {"name": name, "version": version, "license": license, "text": text.strip("\n")}


def _short(meta) -> str:
    """A package's license in a word or two ("BSD", "Apache 2.0"), from what the package says about itself."""
    said = meta.get("License-Expression") or meta.get("License") or ""
    if not said or len(said) > 30:       # (some put the whole text there)
        kinds = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or () if c.startswith("License :: ")]
        said = kinds[0].removesuffix(" License") if kinds else ""
    return re.sub(r"-\d-Clause", "", said).replace("-", " ")


def packages() -> list[dict]:
    """Every package: name, version, and its license in full, with where its source code is."""
    parts = []
    for name in PACKAGES:
        dist = metadata.distribution(name)
        files = [f for f in dist.files or () if _LICENSE_FILE.search(f.as_posix())]
        if not files:
            raise RuntimeError(f"the package {name} {dist.version} has no license file")
        texts = [f.locate().read_text(encoding="utf-8").strip("\n") for f in files]
        parts.append(_part(name, dist.version, _short(dist.metadata),
                           "\n\n".join([f"https://pypi.org/project/{name}/{dist.version}/", *texts])))
    return parts


def parts() -> list[dict]:
    """All of it, in the order Settings > Licenses shows it."""
    notice, own, python = ((BUNDLE / f).read_text(encoding="utf-8") for f in ("THIRD-PARTY.txt", "LICENSE", "THIRD-PARTY-PYTHON.txt"))
    intro, *third = re.split(r"^(\S.*)\n-{4,}\n", notice, flags=re.M)       # (its headings are underlined)
    out = [_part("Voidrec", version.info().get("version") or "", "GPL 3.0", intro.strip("\n") + "\n\n" + own.strip("\n"))]
    for title, text in zip(third[::2], third[1::2]):
        name, _, number = title.partition(" ")
        out.append(_part(name, number, THIRD_PARTY[name], text))
    out.append(_part("Python", platform.python_version(), "PSF", python))
    return out + (json.loads((BUNDLE / PACKAGES_FILE).read_text(encoding="utf-8")) if FROZEN else packages())
