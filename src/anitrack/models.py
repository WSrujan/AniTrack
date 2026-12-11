"""Domain models, enumerations, and input validation for AniTrack."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Optional


class MediaType(str, Enum):
    """Supported library entry types."""

    ANIME = "Anime"
    MANGA = "Manga"

    @classmethod
    def values(cls) -> list[str]:
        """Return display names of all media types."""
        return [item.value for item in cls]


class AnimeStatus(str, Enum):
    """Supported watching statuses for an anime entry."""

    WATCHING = "Watching"
    COMPLETED = "Completed"
    PLANNED = "Planned"
    ON_HOLD = "On Hold"
    DROPPED = "Dropped"

    @classmethod
    def values(cls) -> list[str]:
        """Return display names of all statuses in canonical order."""
        return [status.value for status in cls]


class SortOption(str, Enum):
    """Supported library sorting modes."""

    RECENTLY_UPDATED = "Recently Updated"
    TITLE_ASC = "Title (A–Z)"
    RATING_DESC = "Rating (High–Low)"
    PROGRESS_DESC = "Progress (%)"
    YEAR_DESC = "Release Year (Newest)"

    @classmethod
    def values(cls) -> list[str]:
        """Return display names of all sort options."""
        return [option.value for option in cls]


class ValidationError(ValueError):
    """Raised when user-supplied anime metadata fails validation."""


@dataclass
class Anime:
    """Represents a single anime or manga entry in the user's library."""

    title: str
    media_type: MediaType = MediaType.ANIME
    genre: str = ""
    release_year: Optional[int] = None
    total_episodes: Optional[int] = None  # None indicates an ongoing / unknown episode or chapter count
    watched_episodes: int = 0
    status: AnimeStatus = AnimeStatus.PLANNED
    personal_rating: Optional[float] = None
    cover_image: str = ""
    notes: str = ""
    is_favorite: bool = False
    rewatch_count: int = 0
    start_date: str = ""
    finish_date: str = ""
    id: Optional[int] = None
    created_at: str = ""
    updated_at: str = ""

    @property
    def is_manga(self) -> bool:
        """Return True if this entry is a manga rather than an anime."""
        return self.media_type == MediaType.MANGA

    @property
    def unit_label(self) -> str:
        """Return progress unit abbreviation ('ch' for manga, 'eps' for anime)."""
        return "ch" if self.media_type == MediaType.MANGA else "eps"

    @property
    def is_ongoing(self) -> bool:
        """Return True if the entry has an unknown total episode/chapter count."""
        return self.total_episodes is None

    @property
    def progress_ratio(self) -> Optional[float]:
        """Return watched/read progress as a float in [0.0, 1.0], or None if ongoing."""
        if self.total_episodes is None or self.total_episodes <= 0:
            return None
        return min(1.0, max(0.0, self.watched_episodes / self.total_episodes))

    @property
    def progress_percent(self) -> Optional[int]:
        """Return integer percentage [0, 100] when total episodes/chapters are known."""
        ratio = self.progress_ratio
        return None if ratio is None else round(ratio * 100)

    @property
    def episodes_display(self) -> str:
        """Return a human-readable episode/chapter progress string."""
        total_label = "?" if self.total_episodes is None else str(self.total_episodes)
        return f"{self.watched_episodes} / {total_label} {self.unit_label}"

    @property
    def genres_list(self) -> list[str]:
        """Return normalized individual genres extracted from the comma-separated field."""
        return [part.strip() for part in self.genre.split(",") if part.strip()]


@dataclass(frozen=True)
class DashboardSummary:
    """Aggregated counts and recent entries displayed on the Dashboard."""

    total_anime: int
    anime_count: int
    manga_count: int
    watching_count: int
    completed_count: int
    planned_count: int
    on_hold_count: int
    dropped_count: int
    total_episodes_watched: int
    total_chapters_read: int
    favorites_count: int
    recently_updated: list[Anime]


@dataclass(frozen=True)
class StatisticsSummary:
    """Aggregated analytics displayed on the Statistics view."""

    total_anime: int
    anime_count: int
    manga_count: int
    total_episodes_watched: int
    total_chapters_read: int
    total_rewatches: int
    estimated_watch_hours: float
    completion_rate: float
    average_rating: Optional[float]
    rated_count: int
    favorites_count: int
    ongoing_count: int
    favorite_genres: list[tuple[str, int]]
    status_breakdown: list[tuple[AnimeStatus, int, float]]
    score_distribution: list[tuple[int, int]]


MIN_YEAR = 1917
MAX_YEAR = 2100
MAX_EPISODES = 10000
MAX_TITLE_LENGTH = 200
MAX_GENRE_LENGTH = 200
MAX_NOTES_LENGTH = 2000
MAX_COVER_PATH_LENGTH = 500


def sanitize_text(value: str, *, allow_newlines: bool = False) -> str:
    """Remove null bytes and unsafe control characters from user input."""
    cleaned_chars: list[str] = []
    for ch in value:
        if ch == "\x00":
            continue
        if ord(ch) < 32 and not (allow_newlines and ch in ("\n", "\r", "\t")):
            continue
        cleaned_chars.append(ch)
    return "".join(cleaned_chars)


def normalize_genres(raw_genre: str) -> str:
    """Normalize a comma-separated genre string while preserving order and uniqueness."""
    safe_raw = sanitize_text(raw_genre)
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in safe_raw.split(","):
        genre = " ".join(item.strip().split())
        if genre and genre.lower() not in seen:
            seen.add(genre.lower())
            cleaned.append(genre)
    return ", ".join(cleaned)


def parse_optional_int(raw_value: str | int | None, field_name: str) -> Optional[int]:
    """Parse an optional integer field from UI text or Python value."""
    if raw_value is None:
        return None
    if isinstance(raw_value, bool):
        raise ValidationError(f"{field_name} must be a whole number.")
    if isinstance(raw_value, int):
        return raw_value
    text = raw_value.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise ValidationError(f"{field_name} must be a valid whole number.") from exc


def parse_optional_float(raw_value: str | float | int | None, field_name: str) -> Optional[float]:
    """Parse an optional numeric rating from UI text or Python value."""
    if raw_value is None:
        return None
    if isinstance(raw_value, bool):
        raise ValidationError(f"{field_name} must be a number.")
    if isinstance(raw_value, (int, float)):
        return float(raw_value)
    text = raw_value.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise ValidationError(f"{field_name} must be a valid number.") from exc


def parse_optional_date(raw_value: Optional[str], field_name: str) -> str:
    """Validate an optional ISO date string (YYYY-MM-DD)."""
    if not raw_value:
        return ""
    cleaned = sanitize_text(raw_value).strip()
    if not cleaned:
        return ""
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValidationError(f"{field_name} must use YYYY-MM-DD format (e.g., 2026-04-15).") from exc
    if not (MIN_YEAR <= parsed.year <= MAX_YEAR):
        raise ValidationError(f"{field_name} year must be between {MIN_YEAR} and {MAX_YEAR}.")
    return parsed.isoformat()


def validate_anime_data(
    *,
    title: str,
    media_type: MediaType | str = MediaType.ANIME,
    genre: str = "",
    release_year: str | int | None = None,
    total_episodes: str | int | None = None,
    watched_episodes: str | int = 0,
    status: AnimeStatus | str = AnimeStatus.PLANNED,
    personal_rating: str | float | int | None = None,
    cover_image: str = "",
    notes: str = "",
    is_favorite: bool = False,
    rewatch_count: str | int = 0,
    start_date: str = "",
    finish_date: str = "",
) -> Anime:
    """Validate and normalize raw user input into a clean Anime/Manga instance."""
    if isinstance(media_type, MediaType):
        parsed_media_type = media_type
    else:
        try:
            parsed_media_type = MediaType(media_type.strip())
        except ValueError as exc:
            raise ValidationError(f"Invalid media type: {media_type}") from exc

    unit_name = "chapters" if parsed_media_type == MediaType.MANGA else "episodes"

    clean_title = " ".join(sanitize_text(title).strip().split())
    if not clean_title:
        raise ValidationError("Title is required.")
    if len(clean_title) > MAX_TITLE_LENGTH:
        raise ValidationError(f"Title cannot exceed {MAX_TITLE_LENGTH} characters.")

    clean_genre = normalize_genres(genre)
    if len(clean_genre) > MAX_GENRE_LENGTH:
        raise ValidationError(f"Genres cannot exceed {MAX_GENRE_LENGTH} characters.")

    parsed_year = parse_optional_int(release_year, "Release year")
    if parsed_year is not None and not (MIN_YEAR <= parsed_year <= MAX_YEAR):
        raise ValidationError(f"Release year must be between {MIN_YEAR} and {MAX_YEAR}.")

    parsed_total = parse_optional_int(total_episodes, f"Total {unit_name}")
    if parsed_total is not None and not (1 <= parsed_total <= MAX_EPISODES):
        raise ValidationError(f"Total {unit_name} must be between 1 and {MAX_EPISODES}.")

    parsed_watched = parse_optional_int(watched_episodes, f"Watched/Read {unit_name}")
    if parsed_watched is None:
        parsed_watched = 0
    if not (0 <= parsed_watched <= MAX_EPISODES):
        raise ValidationError(f"Progress must be between 0 and {MAX_EPISODES} {unit_name}.")

    if parsed_total is not None and parsed_watched > parsed_total:
        raise ValidationError(f"Completed {unit_name} cannot exceed total {unit_name}.")

    if isinstance(status, AnimeStatus):
        parsed_status = status
    else:
        try:
            parsed_status = AnimeStatus(status.strip())
        except ValueError as exc:
            raise ValidationError(f"Invalid status: {status}") from exc

    parsed_rating = parse_optional_float(personal_rating, "Personal rating")
    if parsed_rating is not None:
        if not (0.0 <= parsed_rating <= 10.0):
            raise ValidationError("Personal rating must be between 0.0 and 10.0.")
        parsed_rating = round(parsed_rating, 1)

    clean_notes = sanitize_text(notes, allow_newlines=True).strip()
    if len(clean_notes) > MAX_NOTES_LENGTH:
        raise ValidationError(f"Notes cannot exceed {MAX_NOTES_LENGTH} characters.")

    if "\x00" in cover_image:
        raise ValidationError("Cover image path contains invalid characters.")
    clean_cover = sanitize_text(cover_image).strip()
    if len(clean_cover) > MAX_COVER_PATH_LENGTH:
        raise ValidationError(f"Cover image path cannot exceed {MAX_COVER_PATH_LENGTH} characters.")

    parsed_rewatches = parse_optional_int(rewatch_count, "Rewatch/Reread count")
    if parsed_rewatches is None:
        parsed_rewatches = 0
    if not (0 <= parsed_rewatches <= 999):
        raise ValidationError("Rewatch/Reread count must be between 0 and 999.")

    clean_start = parse_optional_date(start_date, "Start date")
    clean_finish = parse_optional_date(finish_date, "Finish date")
    if clean_start and clean_finish and clean_finish < clean_start:
        raise ValidationError("Finish date cannot be earlier than start date.")

    return Anime(
        title=clean_title,
        media_type=parsed_media_type,
        genre=clean_genre,
        release_year=parsed_year,
        total_episodes=parsed_total,
        watched_episodes=parsed_watched,
        status=parsed_status,
        personal_rating=parsed_rating,
        cover_image=clean_cover,
        notes=clean_notes,
        is_favorite=bool(is_favorite),
        rewatch_count=parsed_rewatches,
        start_date=clean_start,
        finish_date=clean_finish,
    )
