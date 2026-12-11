"""Theme palettes, typography, status colors, and cover-image loading for AniTrack."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from anitrack.models import AnimeStatus

# Cap decoded image pixel count (~40 MP) to guard against decompression bombs.
Image.MAX_IMAGE_PIXELS = 40_000_000

# Tuples follow CustomTkinter's (light_mode_color, dark_mode_color) convention.
PALETTE = {
    "bg_window": ("#F5F3FF", "#0E0D16"),
    "bg_sidebar": ("#EDE9FE", "#141320"),
    "bg_card": ("#FFFFFF", "#1B1929"),
    "bg_card_alt": ("#F8F6FF", "#232036"),
    "bg_input": ("#F3F0FF", "#161423"),
    "border": ("#DDD6FE", "#2D2945"),
    "text_primary": ("#1E1B2E", "#F4F3FA"),
    "text_secondary": ("#5B5478", "#A7A2C2"),
    "text_muted": ("#7C7499", "#746F8E"),
    "accent": ("#7C3AED", "#8B5CF6"),
    "accent_hover": ("#6D28D9", "#7C3AED"),
    "accent_soft": ("#DDD6FE", "#2B224D"),
    "accent_text": ("#5B21B6", "#C4B5FD"),
    "nav_hover": ("#E4DDFF", "#211E33"),
    "nav_active": ("#7C3AED", "#7C3AED"),
    "danger": ("#DC2626", "#EF4444"),
    "danger_hover": ("#B91C1C", "#DC2626"),
    "danger_soft": ("#FEE2E2", "#3B1820"),
    "success": ("#059669", "#10B981"),
    "warning": ("#D97706", "#F59E0B"),
    "favorite_on": ("#E11D48", "#F43F5E"),
    "favorite_off": ("#9CA3AF", "#6B6785"),
    "progress_track": ("#E9E4FA", "#2A2640"),
}

STATUS_COLORS: dict[AnimeStatus, tuple[str, str]] = {
    AnimeStatus.WATCHING: ("#7C3AED", "#8B5CF6"),
    AnimeStatus.COMPLETED: ("#059669", "#10B981"),
    AnimeStatus.PLANNED: ("#2563EB", "#3B82F6"),
    AnimeStatus.ON_HOLD: ("#D97706", "#F59E0B"),
    AnimeStatus.DROPPED: ("#DC2626", "#EF4444"),
}

_COVER_CACHE: dict[tuple[str, str, tuple[int, int]], ctk.CTkImage] = {}
_FONT_CACHE: dict[tuple[int, str], ctk.CTkFont] = {}
COVER_DOWNLOAD_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="anitrack-cover")


def get_font(size: int, weight: str = "normal") -> ctk.CTkFont:
    """Return a cached CTkFont instance to reduce font allocations across cards."""
    key = (size, weight)
    font = _FONT_CACHE.get(key)
    if font is None:
        font = ctk.CTkFont(size=size, weight=weight)
        _FONT_CACHE[key] = font
    return font


def _create_placeholder_image(title: str, size: tuple[int, int]) -> Image.Image:
    """Render an offline gradient placeholder when no valid cover image exists."""
    width, height = size
    img = Image.new("RGB", (width, height), (28, 24, 46))
    draw = ImageDraw.Draw(img)

    for y in range(height):
        t = y / max(1, height - 1)
        r = int(28 + (91 - 28) * t)
        g = int(24 + (33 - 24) * t)
        b = int(46 + (182 - 46) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    words = [w for w in title.replace(";", " ").split() if w and w[0].isalnum()]
    initials = "".join(w[0].upper() for w in words[:2]) or "AT"

    font: ImageFont.ImageFont | ImageFont.FreeTypeFont
    try:
        font = ImageFont.truetype("segoeui.ttf", size=max(18, width // 4))
    except OSError:
        font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), initials, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text(
        ((width - tw) / 2, (height - th) / 2 - 4),
        initials,
        fill=(244, 240, 255),
        font=font,
    )
    return img


MAX_LOCAL_COVER_BYTES = 15 * 1024 * 1024  # 15 MiB limit for local cover files


def load_cover_ctk_image(
    cover_path: str,
    title: str,
    size: tuple[int, int] = (104, 148),
) -> ctk.CTkImage:
    """Load and resize a local cover image or fall back gracefully to a placeholder."""
    normalized = cover_path.strip() if cover_path else ""
    cache_key = (normalized, title if not normalized else "", size)
    if cache_key in _COVER_CACHE:
        return _COVER_CACHE[cache_key]

    pil_img: Image.Image | None = None
    if normalized and "\x00" not in normalized:
        path = Path(normalized)
        try:
            if not path.is_symlink() and path.is_file() and path.stat().st_size <= MAX_LOCAL_COVER_BYTES:
                with Image.open(path) as loaded:
                    pil_img = loaded.convert("RGB").resize(size, Image.Resampling.LANCZOS)
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError, ValueError):
            pil_img = None

    if pil_img is None:
        pil_img = _create_placeholder_image(title, size)
        cache_key = ("__placeholder__", title, size)
        if cache_key in _COVER_CACHE:
            return _COVER_CACHE[cache_key]

    ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=size)
    if len(_COVER_CACHE) > 250:
        _COVER_CACHE.clear()
    _COVER_CACHE[cache_key] = ctk_img
    return ctk_img


def clear_cover_cache() -> None:
    """Clear the cached cover images (e.g. after editing an entry's cover)."""
    _COVER_CACHE.clear()


def refresh_scroll_region(scrollable: ctk.CTkScrollableFrame, *, reset_top: bool = False) -> None:
    """Safely recalculate a CTkScrollableFrame canvas scrollregion after layout changes."""

    def _apply() -> None:
        try:
            if not scrollable.winfo_exists():
                return
            canvas = scrollable._parent_canvas  # noqa: SLF001 - CTk internal canvas
            scrollable.update_idletasks()
            bbox = canvas.bbox("all")
            if bbox is not None:
                canvas.configure(scrollregion=bbox)
            if reset_top:
                canvas.yview_moveto(0.0)
        except Exception:
            pass

    scrollable.after_idle(_apply)


class SmoothScrollableFrame(ctk.CTkScrollableFrame):
    """CTkScrollableFrame tuned to avoid Windows scroll blur and wheel backlog."""

    def __init__(self, master: Any, **kwargs: Any) -> None:
        self._pending_wheel_y = 0
        self._pending_wheel_x = 0
        self._wheel_flush_id: Optional[str] = None
        super().__init__(master, **kwargs)
        self._parent_canvas.configure(yscrollincrement=18, xscrollincrement=18)

    def _set_scroll_increments(self) -> None:
        self._parent_canvas.configure(xscrollincrement=18, yscrollincrement=18)

    def destroy(self) -> None:
        if self._wheel_flush_id is not None:
            try:
                self.after_cancel(self._wheel_flush_id)
            except Exception:
                pass
            self._wheel_flush_id = None
        super().destroy()

    def _mouse_wheel_all(self, event: Any) -> None:
        try:
            if not self.winfo_exists() or not self.winfo_ismapped():
                return
            if not self._check_if_valid_scroll(event.widget):
                return
        except Exception:
            return
        delta = getattr(event, "delta", 0)
        if delta == 0:
            num = getattr(event, "num", 0)
            delta = 120 if num == 4 else (-120 if num == 5 else 0)
        if delta == 0:
            return

        if self._shift_pressed:
            self._pending_wheel_x += delta
        else:
            self._pending_wheel_y += delta

        if self._wheel_flush_id is None:
            self._wheel_flush_id = self.after(14, self._flush_wheel_scroll)

    def _flush_wheel_scroll(self) -> None:
        self._wheel_flush_id = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return

        dy = self._pending_wheel_y
        dx = self._pending_wheel_x
        self._pending_wheel_y = 0
        self._pending_wheel_x = 0

        scrolled = False
        if dy != 0 and self._parent_canvas.yview() != (0.0, 1.0):
            steps = int(round(-dy / 40.0))
            if steps == 0:
                steps = -1 if dy > 0 else 1
            self._parent_canvas.yview_scroll(steps, "units")
            scrolled = True

        if dx != 0 and self._parent_canvas.xview() != (0.0, 1.0):
            steps_x = int(round(-dx / 40.0))
            if steps_x == 0:
                steps_x = -1 if dx > 0 else 1
            self._parent_canvas.xview_scroll(steps_x, "units")
            scrolled = True

        if scrolled:
            self._parent_canvas.update_idletasks()
