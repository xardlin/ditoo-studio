"""Windows SMTC 'Now Playing' monitor and 16x16 frame renderer."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

from PIL import Image

import protocol
import weather_text

try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
    )
    from winrt.windows.storage.streams import (
        Buffer,
        DataReader,
        InputStreamOptions,
    )

    WINRT_AVAILABLE = True
except Exception:
    MediaManager = None  # type: ignore[assignment]
    PlaybackStatus = None  # type: ignore[assignment]
    Buffer = None  # type: ignore[assignment]
    DataReader = None  # type: ignore[assignment]
    InputStreamOptions = None  # type: ignore[assignment]
    WINRT_AVAILABLE = False

MAX_COVER_BYTES = 2 * 1024 * 1024
MAX_BLE_ANIM_BYTES = 14_000


@dataclass
class NowPlayingTrack:
    title: str
    artist: str
    source: str
    is_playing: bool
    cover_rgb: bytes | None = None
    track_key: str = ""


def _safe_close(obj: object) -> None:
    if obj is None:
        return
    close = getattr(obj, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _thumbnail_to_16x16_rgb(raw: bytes) -> bytes | None:
    if not raw or len(raw) > MAX_COVER_BYTES:
        return None
    try:
        with Image.open(BytesIO(raw)) as img:
            rgba = img.convert("RGBA")
            w, h = rgba.size
            if w <= 0 or h <= 0:
                return None
            side = min(w, h)
            left = (w - side) // 2
            top = (h - side) // 2
            sq = rgba.crop((left, top, left + side, top + side))
            resized = sq.resize((16, 16), Image.Resampling.LANCZOS)
            bg = Image.new("RGBA", (16, 16), (12, 8, 22, 255))
            return Image.alpha_composite(bg, resized).convert("RGB").tobytes()
    except Exception:
        return None


def _music_note_frame() -> bytes:
    art = [
        "................",
        ".........pppppp.",
        ".........pwwwwp.",
        ".........pppppp.",
        ".........p....p.",
        ".........p....p.",
        ".........p....p.",
        ".........p....p.",
        ".........p..ppp.",
        "......pppp.pwwwp",
        ".....pwwwp.pwwwp",
        ".....pwwwp..ppp.",
        "......ppp.......",
        "................",
        "................",
        "................",
    ]
    pal = {
        ".": (18, 10, 32),
        "p": (255, 130, 200),
        "w": (255, 225, 242),
    }
    out = bytearray(768)
    idx = 0
    for row in art:
        for ch in row:
            r, g, b = pal[ch]
            out[idx] = r
            out[idx + 1] = g
            out[idx + 2] = b
            idx += 3
    return bytes(out)


class NowPlayingMonitor:
    """Reads the active Windows media session via SMTC with cached cover art."""

    def __init__(self) -> None:
        self._manager = None
        self._init_failed = False
        self._last_cover_key = ""
        self._last_cover_rgb: bytes | None = None
        self._last_error = ""

    @property
    def available(self) -> bool:
        return WINRT_AVAILABLE and not self._init_failed

    async def _read_thumbnail_rgb(self, thumb_ref) -> bytes | None:
        if thumb_ref is None:
            return None
        stream = None
        reader = None
        try:
            stream = await thumb_ref.open_read_async()
            size = int(getattr(stream, "size", 0) or 0)
            if size <= 0 or size > MAX_COVER_BYTES:
                return None
            if Buffer is not None and DataReader is not None and InputStreamOptions is not None:
                buf = Buffer(size)
                res = await stream.read_async(buf, size, InputStreamOptions.READ_AHEAD)
                length = int(getattr(res, "length", 0) or 0)
                if length <= 0 or length > MAX_COVER_BYTES:
                    return None
                reader = DataReader.from_buffer(res)
                raw = bytearray(length)
                reader.read_bytes(raw)
                return _thumbnail_to_16x16_rgb(bytes(raw))
            reader = DataReader(stream)
            loaded = int(await reader.load_async(size))
            if loaded <= 0 or loaded > MAX_COVER_BYTES:
                return None
            raw = bytearray(loaded)
            reader.read_bytes(raw)
            return _thumbnail_to_16x16_rgb(bytes(raw))
        except Exception as exc:
            self._last_error = str(exc) or exc.__class__.__name__
            return None
        finally:
            _safe_close(reader)
            _safe_close(stream)

    async def poll(self) -> NowPlayingTrack | None:
        if not self.available:
            return None
        if self._manager is None:
            try:
                self._manager = await MediaManager.request_async()
            except Exception as exc:
                self._init_failed = True
                self._last_error = str(exc) or exc.__class__.__name__
                return None

        try:
            session = self._manager.get_current_session()
            if session is None:
                self._last_error = ""
                return None
            playback = session.get_playback_info()
            status = playback.playback_status if playback is not None else None
            is_playing = bool(PlaybackStatus is not None and status == PlaybackStatus.PLAYING)

            props = await session.try_get_media_properties_async()
            title = (getattr(props, "title", "") or "").strip() if props is not None else ""
            artist = (getattr(props, "artist", "") or "").strip() if props is not None else ""
            source = (getattr(session, "source_app_user_model_id", "") or "").strip()
            track_key = f"{source}|{artist}|{title}"

            if track_key != self._last_cover_key:
                thumb_ref = getattr(props, "thumbnail", None) if props is not None else None
                cover = await self._read_thumbnail_rgb(thumb_ref)
                self._last_cover_key = track_key
                self._last_cover_rgb = cover
            cover_rgb = self._last_cover_rgb

            self._last_error = ""
            return NowPlayingTrack(
                title=title,
                artist=artist,
                source=source,
                is_playing=is_playing,
                cover_rgb=cover_rgb,
                track_key=track_key,
            )
        except Exception as exc:
            self._last_error = str(exc) or exc.__class__.__name__
            return None

    def status_dict(self, enabled: bool, active: bool, track: NowPlayingTrack | None = None) -> dict:
        if not self.available:
            state = "unavailable"
        elif not enabled:
            state = "disabled"
        elif active and track is not None and track.is_playing:
            state = "playing"
        elif track is not None and not track.is_playing:
            state = "paused"
        elif self._last_error:
            state = "error"
        else:
            state = "idle"
        return {
            "available": self.available,
            "enabled": bool(enabled),
            "active": bool(active),
            "status": state,
            "title": track.title if track is not None else "",
            "artist": track.artist if track is not None else "",
            "source": track.source if track is not None else "",
            "has_cover": bool(track is not None and track.cover_rgb and len(track.cover_rgb) == 768),
            "track_key": track.track_key if track is not None else "",
        }


def render_now_playing_frames(
    track: NowPlayingTrack,
    show_cover: bool = True,
    scroll_text: bool = True,
    max_frames: int = 16,
) -> list[tuple[bytes, int]]:
    """Render cover art and/or scrolling track label into BLE-sized 16x16 frames."""
    cap = max(1, int(max_frames))
    frames: list[tuple[bytes, int]] = []
    has_cover = bool(show_cover and track.cover_rgb and len(track.cover_rgb) == 768)
    if has_cover:
        frames.append((track.cover_rgb, 1200))  # type: ignore[arg-type]

    label_parts = [p.strip() for p in (track.artist, track.title) if p and p.strip()]
    if scroll_text and label_parts and len(frames) < cap:
        label = " — ".join(label_parts)
        text_cap = cap - len(frames)
        text_frames = weather_text.render_scrolling_text(
            label,
            color=(255, 196, 224),
            bg=(14, 10, 24),
            speed_ms=95,
            max_frames=text_cap,
        )
        frames.extend(text_frames[:text_cap])

    if not frames:
        return [(_music_note_frame(), 1000)]

    frames = frames[:cap]
    while len(frames) > 1:
        encoded = protocol.encode_animation_frames(frames)
        if len(encoded) <= MAX_BLE_ANIM_BYTES:
            return frames
        frames.pop()
    return frames
