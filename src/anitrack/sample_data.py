"""Curated offline sample anime dataset and local cover-art generator for AniTrack."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from anitrack.models import AnimeStatus
from anitrack.service import AnimeService

SAMPLE_ANIME_ENTRIES: list[dict[str, Any]] = [
    {
        "title": "Frieren: Beyond Journey's End",
        "genre": "Adventure, Drama, Fantasy",
        "release_year": 2023,
        "total_episodes": 28,
        "watched_episodes": 28,
        "status": AnimeStatus.COMPLETED,
        "personal_rating": 9.6,
        "notes": "Quiet, reflective pacing with breathtaking music and emotional depth.",
        "is_favorite": True,
        "palette": ("#2E1065", "#7C3AED"),
    },
    {
        "title": "Dungeon Meshi",
        "genre": "Adventure, Comedy, Fantasy",
        "release_year": 2024,
        "total_episodes": 24,
        "watched_episodes": 19,
        "status": AnimeStatus.WATCHING,
        "personal_rating": 8.9,
        "notes": "Clever worldbuilding disguised as a cozy monster-cooking show.",
        "is_favorite": True,
        "palette": ("#1E1B4B", "#A855F7"),
    },
    {
        "title": "One Piece",
        "genre": "Action, Adventure, Fantasy",
        "release_year": 1999,
        "total_episodes": None,  # Ongoing series with unknown total episode count
        "watched_episodes": 1108,
        "status": AnimeStatus.WATCHING,
        "personal_rating": 9.2,
        "notes": "Egghead arc animation has been phenomenal.",
        "is_favorite": True,
        "palette": ("#311042", "#9333EA"),
    },
    {
        "title": "Steins;Gate",
        "genre": "Drama, Sci-Fi, Thriller",
        "release_year": 2011,
        "total_episodes": 24,
        "watched_episodes": 24,
        "status": AnimeStatus.COMPLETED,
        "personal_rating": 9.5,
        "notes": "Still one of the tightest time-travel narratives ever written.",
        "is_favorite": True,
        "palette": ("#172554", "#6D28D9"),
    },
    {
        "title": "Apothecary Diaries",
        "genre": "Drama, Mystery, Historical",
        "release_year": 2023,
        "total_episodes": 24,
        "watched_episodes": 14,
        "status": AnimeStatus.WATCHING,
        "personal_rating": 8.8,
        "notes": "Maomao solving court mysteries never gets old.",
        "is_favorite": False,
        "palette": ("#3B0764", "#C084FC"),
    },
    {
        "title": "Vinland Saga",
        "genre": "Action, Adventure, Drama",
        "release_year": 2019,
        "total_episodes": 24,
        "watched_episodes": 10,
        "status": AnimeStatus.ON_HOLD,
        "personal_rating": 8.5,
        "notes": "Paused mid-season to binge on a weekend.",
        "is_favorite": False,
        "palette": ("#1E293B", "#7C3AED"),
    },
    {
        "title": "Mob Psycho 100",
        "genre": "Action, Comedy, Supernatural",
        "release_year": 2016,
        "total_episodes": 12,
        "watched_episodes": 0,
        "status": AnimeStatus.PLANNED,
        "personal_rating": None,
        "notes": "Recommended by friends for Studio Bones sakuga.",
        "is_favorite": False,
        "palette": ("#27272A", "#8B5CF6"),
    },
    {
        "title": "Case Closed (Detective Conan)",
        "genre": "Mystery, Comedy, Police",
        "release_year": 1996,
        "total_episodes": None,  # Ongoing series
        "watched_episodes": 142,
        "status": AnimeStatus.ON_HOLD,
        "personal_rating": 7.8,
        "notes": "Watching classic cases occasionally.",
        "is_favorite": False,
        "palette": ("#1E1B4B", "#6366F1"),
    },
    {
        "title": "Glasslip",
        "genre": "Drama, Romance, Slice of Life",
        "release_year": 2014,
        "total_episodes": 13,
        "watched_episodes": 4,
        "status": AnimeStatus.DROPPED,
        "personal_rating": 5.0,
        "notes": "Pretty visuals, but the plot didn't click for me.",
        "is_favorite": False,
        "palette": ("#3F1D38", "#9333EA"),
    },
]


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    color = hex_color.lstrip("#")
    return (int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16))


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for font_name in ("segoeui.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(font_name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def generate_cover_poster(
    title: str,
    genre: str,
    output_path: Path,
    palette: tuple[str, str] = ("#1E1B4B", "#7C3AED"),
) -> Path:
    """Create a stylized vertical cover poster PNG locally using Pillow."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 240, 340
    top_rgb = _hex_to_rgb(palette[0])
    bottom_rgb = _hex_to_rgb(palette[1])

    img = Image.new("RGB", (width, height), top_rgb)
    draw = ImageDraw.Draw(img)

    # Smooth vertical gradient
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Subtle geometric accent rings
    draw.ellipse((125, -35, 275, 115), outline=(255, 255, 255), width=2)
    draw.ellipse((-45, 195, 115, 355), outline=(220, 200, 255), width=2)

    # Initials monogram badge in center-top
    words = [w for w in title.replace(";", " ").split() if w[0].isalnum()]
    initials = "".join(w[0].upper() for w in words[:2]) or "AT"
    mono_font = _load_font(48)
    bbox = draw.textbbox((0, 0), initials, font=mono_font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    draw.rounded_rectangle((68, 72, 172, 176), radius=20, fill=(15, 14, 23))
    draw.text(
        (120 - text_w / 2, 120 - text_h / 2),
        initials,
        fill=(244, 240, 255),
        font=mono_font,
    )

    # Bottom title plate
    draw.rectangle((0, 224, width, height), fill=(15, 14, 23))
    title_font = _load_font(16)
    sub_font = _load_font(12)

    # Wrap title cleanly onto up to 2 lines
    lines: list[str] = []
    current = ""
    for word in title.split():
        candidate = f"{current} {word}".strip()
        if len(candidate) <= 21:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
        if len(lines) == 2:
            break
    if current and len(lines) < 2:
        lines.append(current)
    if len(lines) == 2 and len(" ".join(lines)) < len(title):
        lines[1] = lines[1][:18].rstrip() + "..."

    y_pos = 242
    for line in lines:
        draw.text((16, y_pos), line, fill=(248, 250, 252), font=title_font)
        y_pos += 22

    primary_genre = genre.split(",")[0].strip() if genre else "Anime"
    draw.text((16, 300), primary_genre.upper(), fill=(196, 181, 253), font=sub_font)

    img.save(output_path, format="PNG")
    return output_path


def seed_sample_data(service: AnimeService, covers_dir: Path, *, only_if_empty: bool = True) -> int:
    """Populate the database with curated sample anime and local cover images.

    Returns the number of inserted records.
    """
    if only_if_empty and service.db.count_anime() > 0:
        return 0

    inserted = 0
    for idx, entry in enumerate(SAMPLE_ANIME_ENTRIES, start=1):
        cover_path = covers_dir / f"sample_{idx:02d}.png"
        if not cover_path.exists():
            generate_cover_poster(
                title=entry["title"],
                genre=entry["genre"],
                output_path=cover_path,
                palette=entry["palette"],
            )

        service.add_anime(
            title=entry["title"],
            genre=entry["genre"],
            release_year=entry["release_year"],
            total_episodes=entry["total_episodes"],
            watched_episodes=entry["watched_episodes"],
            status=entry["status"],
            personal_rating=entry["personal_rating"],
            cover_image=str(cover_path),
            notes=entry["notes"],
            is_favorite=entry["is_favorite"],
        )
        inserted += 1

    return inserted
