"""Voidrec's icon, drawn in code (no image files to ship): a gold horned creature with one eye on a dark tile. The eye is
half shut; while a game is being recorded it is wide open and red.

Used for the tray icon, the exe's icon (build.py) and the browser tab (favicon). Standard library only."""
from __future__ import annotations

import math
import struct
import threading

BG = (0x1c, 0x1c, 0x1f)
EDGE = (0x3a, 0x3a, 0x42)
GOLD = (0xc8, 0xaa, 0x6e)
RED = (0xe5, 0x48, 0x4d)
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
FILE_SIZES = (16, 20, 24, 30, 32, 36, 40, 48, 64)     # file(): the taskbar and the notifications at 100 % to 250 % scaling

# The creature is laid out on a 256 px tile. Its outline: a start point, then quadratic curves (control point, end point).
HEAD_START = (36, 34)
HEAD_CURVES = (((62, 80), (100, 82)), ((128, 74), (156, 82)), ((194, 80), (220, 34)), ((240, 98), (208, 126)),
               ((230, 224), (128, 224)), ((26, 224), (48, 126)), ((16, 98), (36, 34)))


def _outline(steps: int = 10) -> list:
    """The head as a polygon."""
    points, (x0, y0) = [], HEAD_START
    for (cx, cy), (x1, y1) in HEAD_CURVES:
        for i in range(1, steps + 1):
            t = i / steps
            points.append(((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1,
                           (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1))
        x0, y0 = x1, y1
    return points


HEAD = _outline()
# each edge ready for the distance: start, direction, 1 / length squared
EDGES = [(ax, ay, bx - ax, by - ay, 1 / ((bx - ax) ** 2 + (by - ay) ** 2))
         for (ax, ay), (bx, by) in zip(HEAD, HEAD[1:] + HEAD[:1])]


def _head(x: float, y: float) -> float:
    """Signed distance to the head, in 256ths of the tile."""
    best, inside = 1e9, False
    for ax, ay, dx, dy, inv in EDGES:
        px, py = x - ax, y - ay
        t = min(1.0, max(0.0, (px * dx + py * dy) * inv))
        best = min(best, (px - t * dx) ** 2 + (py - t * dy) ** 2)
        if (ay > y) != (ay + dy > y) and x < ax + dx * (y - ay) / dy:
            inside = not inside
    return -math.sqrt(best) if inside else math.sqrt(best)


def _cover(d: float) -> float:
    """Signed distance (pixels, negative inside) -> how much of the pixel the shape covers (anti-aliasing)."""
    return min(1.0, max(0.0, 0.5 - d))


def _over(dst, rgb, a):
    """Paint colour rgb with coverage a over the pixel dst = [r, g, b, alpha] (straight alpha, 0..1)."""
    if a <= 0:
        return
    da = dst[3]
    oa = a + da * (1 - a)
    for i in range(3):
        dst[i] = (rgb[i] * a + dst[i] * da * (1 - a)) / oa
    dst[3] = oa


def pixels(size: int, recording: bool = False) -> list:
    """Rows (top first) of (r, g, b, a) 0..255."""
    s = float(size)
    c = s / 2
    half, rad = s / 2, s * 0.22                     # the tile: the whole square, rounded corners
    k = s / 256                                     # one unit of the 256 px layout, in pixels
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            px, py = x + 0.5 - c, y + 0.5 - c
            qx, qy = abs(px) - (half - rad), abs(py) - (half - rad)
            box = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - rad
            p = [0.0, 0.0, 0.0, 0.0]
            _over(p, EDGE, _cover(box))
            _over(p, BG, _cover(box + max(1.0, s / 32)))            # 1 px lighter edge so the tile shows on dark taskbars
            ux, uy = (x + 0.5) / k, (y + 0.5) / k
            _over(p, GOLD, _cover(_head(ux, uy) * k))
            eye = (math.hypot(ux - 128, uy - 148) - 58) * k
            if recording:                                           # wide open and red, with a glint
                _over(p, BG, _cover(eye))
                _over(p, RED, _cover((math.hypot(ux - 128, uy - 148) - 38) * k))
                _over(p, BG, _cover((math.hypot(ux - 144, uy - 132) - 11) * k))
            else:                                                   # the lid hangs over the top of the eye
                _over(p, BG, _cover(max(eye, (133 - uy) * k)))
                _over(p, GOLD, _cover((math.hypot(ux - 128, uy - 164) - 22) * k))
            row.append(tuple(min(255, round(v)) for v in p[:3]) + (min(255, round(p[3] * 255)),))
        rows.append(row)
    return rows


def dib(size: int, recording: bool = False) -> bytes:
    """One icon image in the format inside .ico files (BITMAPINFOHEADER + 32-bit BGRA rows + AND mask).
    Windows' CreateIconFromResourceEx takes exactly this."""
    rows = pixels(size, recording)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    color = b"".join(bytes((b, g, r, a)) for row in reversed(rows) for (r, g, b, a) in row)
    mask_row = ((size + 31) // 32) * 4
    return header + color + bytes(mask_row * size)   # mask all 0: the alpha channel decides


def png(size: int, recording: bool = False) -> bytes:
    """The icon as a PNG file (.ico files store their 256 px image this way: much smaller)."""
    import zlib
    raw = b"".join(bytes([0]) + bytes(v for px in row for v in px) for row in pixels(size, recording))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (bytes([0x89]) + b"PNG" + bytes([13, 10, 26, 10]) + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(recording: bool = False, sizes=ICO_SIZES) -> bytes:
    images = [png(n, recording) if n >= 256 else dib(n, recording) for n in sizes]
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for n, img in zip(sizes, images):
        out += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(img), offset)
        offset += len(img)
    return out + b"".join(images)


_cache: dict = {}
_drawing = threading.Lock()


def file():
    """The icon as a file, for what Windows itself shows of Voidrec: the taskbar button of its window (tray.py) and its
    notifications. Drawn once (half a second) and kept in the cache. Its name changes with the drawing, because Windows
    remembers icons by file name. The files of older drawings stay (50 KB each): a shortcut that Windows made of the window
    names the one of its day, and the taskbar button is a blank page once that is gone (see pins.py)."""
    import zlib
    from .config import DATA
    with _drawing:
        if "file" not in _cache:
            path = DATA / "cache" / f"icon-{zlib.crc32(png(32) + repr(FILE_SIZES).encode()):08x}.ico"
            if not path.is_file():
                write_ico(path, FILE_SIZES)
            _cache["file"] = path
        return _cache["file"]


def favicon() -> bytes:
    if "fav" not in _cache:
        _cache["fav"] = ico(sizes=(16, 32, 48))
    return _cache["fav"]


def write_ico(path, sizes=ICO_SIZES) -> None:
    """Save the icon as a .ico file (for the exe's icon, see build.py), if it is not there yet."""
    from pathlib import Path
    path = Path(path)
    data = ico(sizes=sizes)
    if path.is_file() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
