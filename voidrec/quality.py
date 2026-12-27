"""The recording's smoothness and picture quality: the choices in Settings, what they mean to the encoders, and about how
much room they take.

config.json holds plain numbers (video_fps, video_quality, video_bitrate_mbps); the names people see are only here. A number
written there by hand that is none of the choices is used as it is, and Settings says so."""
from __future__ import annotations

SMOOTHNESS = (30, 50)        # pictures a second. Not 60: with the graphics card flat out it was choppy at 1440p (CLAUDE.md)
DEFAULT_FPS = 50
PROCESSOR_FPS = 30           # the most when the processor has to do the encoding (no usable graphics card): it is the game's too

# The names in Settings and the encoder's number behind each (lower = better picture, bigger files). To change what a name
# means, change it here: NORMAL is the default, which config.json does not hold, so everybody on Normal gets the new number.
# "Smaller files" and "Sharp" are kept in config.json as numbers: when one of those changes, config._migrate must turn the
# old number into the new one, or Settings no longer knows it by its name.
# Picked by the owner's eye on 2026-12-27: one 1440p game at 32 qualities from 16 to 51, beside the same game at quality 15.
# Each is the smallest that still passes: Smaller files looks worse but does not annoy, Normal shows no difference while it
# plays, Sharp none when paused (26 passed too; 25 is what the owner already recorded with).
SMALLER, NORMAL, SHARP = 48, 36, 25
LEVELS = ((SMALLER, "Smaller files"), (NORMAL, "Normal"), (SHARP, "Sharp"))

# What an hour takes at 30 pictures a second and quality 30, sound included: measured on 62 ARAM games with an RTX 3070
BASE_GB = {"1080p": 2.3, "1440p": 3.9}
PIXELS = {"1080p": 1920 * 1080, "1440p": 2560 * 1440}
SIZE_OF = {"h264_nvenc_basic": 1.1, "libx264": 0.85}     # ... and of the same pictures from the others, set against that
SOUND_MBPS = 0.16
GB_PER_MBPS = 3600 / 8 / 1000                            # an hour of one megabit a second
# The most a busy moment may use at 1080p, 30 pictures a second and quality 30. Measured without a limit in the busiest ten
# seconds of 12 games: at most 7.5 with that, 11 at 50 a second (limit_mbps: 14), 19.4 with quality 25 too (23.8)
LIMIT_MBPS = 10
# AMD and Intel are given a bitrate to aim for, not a quality: this part of the limit
AIM = 0.6
BITRATE_ENCODERS = ("h264_amf", "h264_qsv")


def _number(value, default, low, high):
    """A number from config.json; 0, nothing or nonsense = the default."""
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        return default
    return min(high, max(low, n)) if n > 0 else default


def fps(cfg: dict, encoder: str | None = None) -> int:
    """Pictures a second that `encoder` records with these settings."""
    n = int(_number(cfg.get("video_fps"), DEFAULT_FPS, 1, 240))
    return min(n, PROCESSOR_FPS) if encoder == "libx264" else n


def level(cfg: dict) -> int:
    """The encoder's quality number (1-51, lower = better)."""
    return int(_number(cfg.get("video_quality"), NORMAL, 1, 51))


def own_limit(cfg: dict) -> float:
    """The bitrate limit written in config.json (Mbps at 1080p), 0 = none: it follows the choices."""
    return _number(cfg.get("video_bitrate_mbps"), 0, 0.1, 1000)


def weight(rate: float, quality: float) -> float:
    """How much bigger than 30 pictures a second at quality 30. Measured (RTX 3070): 50 a second 1.4 times, 60 about 1.55;
    quality 25 1.7 times. It holds for the other qualities too: a whole 1440p game came within 10% of it at 32 of them, from 16 to 51."""
    return (rate / 30) ** 0.66 * 1.7 ** ((30 - quality) / 5)


def limit_mbps(cfg: dict, rate: int, pixels: int) -> float:
    """The most a busy moment may use. It grows with the pictures a second and the quality, or it would take back in every
    fight what they are for. For 1080p; a bigger picture gets more, by its size (a smaller one never less)."""
    return round((own_limit(cfg) or LIMIT_MBPS * weight(rate, level(cfg))) * max(1.0, pixels / PIXELS["1080p"]), 1)


def aim_mbps(cfg: dict, rate: int, pixels: int) -> float:
    return round(limit_mbps(cfg, rate, pixels) * AIM, 1)


def gb_per_hour(cfg: dict, rate: int, quality: int, encoder: str | None = None) -> dict:
    """About how many GB an hour of playing takes, by the size the game is played at. Worked out from BASE_GB for
    NVIDIA and the processor; for AMD and Intel from the bitrate they are asked for (they were never measured)."""
    cfg = dict(cfg, video_fps=rate, video_quality=quality)
    out = {}
    for name, gb in BASE_GB.items():
        if encoder in BITRATE_ENCODERS:
            mbps = aim_mbps(cfg, rate, PIXELS[name]) + SOUND_MBPS
        else:
            mbps = gb / GB_PER_MBPS * weight(rate, quality) * SIZE_OF.get(encoder, 1)
            if own_limit(cfg):
                mbps = min(mbps, limit_mbps(cfg, rate, PIXELS[name]) + SOUND_MBPS)
        out[name] = round(mbps * GB_PER_MBPS, 1)
    return out


def for_settings(cfg: dict, encoder: str | None) -> dict:
    """What Settings shows. encoder: what made the last recording on this PC (None: there is none yet)."""
    rate, now = fps(cfg, encoder), level(cfg)
    rates = sorted({*SMOOTHNESS, rate})
    levels = sorted({now, *(v for v, _ in LEVELS)}, reverse=True)
    names = dict(LEVELS)
    return {
        "fps": rate, "quality": now, "encoder": encoder, "byProcessor": encoder == "libx264",
        "ownLimit": own_limit(cfg),
        "smoothness": [{"value": r, "name": f"{r} fps"} for r in rates],
        "levels": [{"value": v, "name": names.get(v, "Custom")} for v in levels],
        "gb": {r: {v: gb_per_hour(cfg, r, v, encoder) for v in levels} for r in rates}}
