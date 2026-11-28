"""Windows toast and sound. Failures are logged and do not stop the listener."""

from __future__ import annotations

import logging
import math
import struct
import time
import wave
from pathlib import Path

from core.paths import SOUND_DIR

LOGGER = logging.getLogger("trade.notify")


def _chime_path() -> Path:
    SOUND_DIR.mkdir(parents=True, exist_ok=True)
    path = SOUND_DIR / "buy.wav"
    if path.exists():
        return path
    rate = 16000
    seconds = 0.35
    frames = int(rate * seconds)
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        chunks = bytearray()
        for index in range(frames):
            value = int(9000 * math.sin(2 * math.pi * 880 * index / rate) * (1 - index / frames))
            chunks.extend(struct.pack("<h", value))
        handle.writeframes(bytes(chunks))
    return path


def play_sound(name: str) -> None:
    try:
        import winsound
    except ImportError:
        LOGGER.warning("Sound is unavailable on this Python build.")
        return
    if name == "chime":
        winsound.PlaySound(str(_chime_path()), winsound.SND_FILENAME | winsound.SND_ASYNC)
        return
    winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)


def post_toast(title: str, message: str) -> None:
    try:
        from winotify import Notification
    except ImportError:
        LOGGER.warning("Desktop notifications need the winotify package.")
        return
    Notification(app_id="TRADE", title=title, msg=message, duration="short").show()


class NotificationService:
    def __init__(self, player=play_sound, poster=post_toast, clock=None) -> None:
        self._player = player
        self._poster = poster
        self._clock = clock or time.monotonic
        self._last: dict[str, float] = {}

    def notify(
        self,
        *,
        symbol: str,
        exchange: str,
        price: float,
        candle_time: str,
        sound_enabled: bool,
        desktop_enabled: bool,
        sound_name: str,
        cooldown_seconds: int,
        timeframe: str = "",
    ) -> str:
        key = f"{exchange}:{symbol}"
        now = float(self._clock())
        previous = self._last.get(key)
        if previous is not None and cooldown_seconds > 0 and (now - previous) < cooldown_seconds:
            return "cooldown"
        if not sound_enabled and not desktop_enabled:
            return "disabled"
        title = f"BUY {symbol}"
        detail = f"{exchange} {timeframe}".strip()
        message = f"{detail} {price:.2f}\n{candle_time}"
        sent_sound = False
        sent_desktop = False
        if sound_enabled:
            try:
                self._player(sound_name)
                sent_sound = True
            except Exception:
                LOGGER.exception("Alert sound failed")
        if desktop_enabled:
            try:
                self._poster(title, message)
                sent_desktop = True
            except Exception:
                LOGGER.exception("Desktop notification failed")
        if sent_sound or sent_desktop:
            self._last[key] = now
        if sent_sound and sent_desktop:
            return "sent"
        if sent_desktop:
            return "desktop"
        if sent_sound:
            return "sound"
        return "failed"
