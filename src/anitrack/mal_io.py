"""MyAnimeList (MAL) XML and JSON import/export helpers with strict input validation."""

from __future__ import annotations

import csv
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from anitrack.models import (
    Anime,
    AnimeStatus,
    MediaType,
    ValidationError,
    validate_anime_data,
)

MAX_IMPORT_BYTES = 10 * 1024 * 1024  # 10 MiB limit for imported XML/JSON backups
_UNSAFE_XML_DECL_RE = re.compile(r"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)

_MAL_STATUS_MAP: dict[str, AnimeStatus] = {
    "watching": AnimeStatus.WATCHING,
    "reading": AnimeStatus.WATCHING,
    "completed": AnimeStatus.COMPLETED,
    "on-hold": AnimeStatus.ON_HOLD,
    "on hold": AnimeStatus.ON_HOLD,
    "dropped": AnimeStatus.DROPPED,
    "plan to watch": AnimeStatus.PLANNED,
    "plan to read": AnimeStatus.PLANNED,
    "planned": AnimeStatus.PLANNED,
}


def _to_mal_status(status: AnimeStatus, media_type: MediaType) -> str:
    if status == AnimeStatus.WATCHING:
        return "Reading" if media_type == MediaType.MANGA else "Watching"
    if status == AnimeStatus.PLANNED:
        return "Plan to Read" if media_type == MediaType.MANGA else "Plan to Watch"
    if status == AnimeStatus.ON_HOLD:
        return "On-Hold"
    return status.value


def _clean_mal_date(raw_date: str | None) -> str:
    if not raw_date:
        return ""
    text = raw_date.strip()
    if not text or text == "0000-00-00" or text.startswith("0000-"):
        return ""
    return text


def export_to_mal_xml(entries: list[Anime], output_path: Path) -> int:
    """Export library entries to MyAnimeList-compatible XML format."""
    if output_path.is_symlink():
        raise ValidationError("Refusing to write to a symbolic link.")

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<myanimelist>",
        "  <myinfo>",
        "    <user_export_type>1</user_export_type>",
        f"    <user_total_entries>{len(entries)}</user_total_entries>",
        "  </myinfo>",
    ]

    for entry in entries:
        is_manga = entry.media_type == MediaType.MANGA
        tag = "manga" if is_manga else "anime"
        title_tag = "manga_title" if is_manga else "series_title"
        total_tag = "manga_chapters" if is_manga else "series_episodes"
        watched_tag = "my_read_chapters" if is_manga else "my_watched_episodes"
        rewatch_tag = "my_times_read" if is_manga else "my_times_watched"

        score_val = int(round(entry.personal_rating)) if entry.personal_rating is not None else 0
        total_val = entry.total_episodes if entry.total_episodes is not None else 0
        status_str = _to_mal_status(entry.status, entry.media_type)
        start_val = entry.start_date or "0000-00-00"
        finish_val = entry.finish_date or "0000-00-00"

        lines.extend(
            [
                f"  <{tag}>",
                f"    <{title_tag}>{escape(entry.title)}</{title_tag}>",
                f"    <{total_tag}>{total_val}</{total_tag}>",
                f"    <{watched_tag}>{entry.watched_episodes}</{watched_tag}>",
                f"    <my_start_date>{escape(start_val)}</my_start_date>",
                f"    <my_finish_date>{escape(finish_val)}</my_finish_date>",
                f"    <my_score>{score_val}</my_score>",
                f"    <my_status>{escape(status_str)}</my_status>",
                f"    <{rewatch_tag}>{entry.rewatch_count}</{rewatch_tag}>",
                f"    <my_comments>{escape(entry.notes)}</my_comments>",
                f"    <anitrack_genre>{escape(entry.genre)}</anitrack_genre>",
                f"    <anitrack_year>{entry.release_year or ''}</anitrack_year>",
                f"    <anitrack_favorite>{int(entry.is_favorite)}</anitrack_favorite>",
                "    <update_on_import>1</update_on_import>",
                f"  </{tag}>",
            ]
        )

    lines.append("</myanimelist>")
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(entries)


def parse_mal_xml(xml_text: str) -> list[Anime]:
    """Safely parse a MyAnimeList XML export string into validated Anime/Manga entries."""
    if len(xml_text.encode("utf-8")) > MAX_IMPORT_BYTES:
        raise ValidationError("XML file exceeds the 10 MiB import size limit.")
    if _UNSAFE_XML_DECL_RE.search(xml_text):
        raise ValidationError("XML contains unsupported DOCTYPE or ENTITY declarations.")

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValidationError(f"Invalid XML format: {exc}") from exc

    parsed_entries: list[Anime] = []
    for tag, mtype in (("anime", MediaType.ANIME), ("manga", MediaType.MANGA)):
        for node in root.findall(tag):
            title_el = node.find("manga_title" if mtype == MediaType.MANGA else "series_title")
            if title_el is None or not (title_el.text or "").strip():
                continue

            total_el = node.find("manga_chapters" if mtype == MediaType.MANGA else "series_episodes")
            watched_el = node.find("my_read_chapters" if mtype == MediaType.MANGA else "my_watched_episodes")
            score_el = node.find("my_score")
            status_el = node.find("my_status")
            rewatch_el = node.find("my_times_read" if mtype == MediaType.MANGA else "my_times_watched")
            start_el = node.find("my_start_date")
            finish_el = node.find("my_finish_date")
            comments_el = node.find("my_comments")
            genre_el = node.find("anitrack_genre")
            year_el = node.find("anitrack_year")
            fav_el = node.find("anitrack_favorite")

            raw_total = (total_el.text or "").strip() if total_el is not None else ""
            total_episodes: int | None = int(raw_total) if raw_total.isdigit() and int(raw_total) > 0 else None

            raw_watched = (watched_el.text or "0").strip() if watched_el is not None else "0"
            watched_episodes = int(raw_watched) if raw_watched.isdigit() else 0
            if total_episodes is not None and watched_episodes > total_episodes:
                watched_episodes = total_episodes

            raw_score = (score_el.text or "").strip() if score_el is not None else ""
            rating: float | None = None
            if raw_score:
                try:
                    num = float(raw_score)
                    if num > 0:
                        rating = min(10.0, num)
                except ValueError:
                    rating = None

            raw_status = (status_el.text or "").strip().lower() if status_el is not None else ""
            status = _MAL_STATUS_MAP.get(raw_status, AnimeStatus.PLANNED)

            raw_rewatch = (rewatch_el.text or "0").strip() if rewatch_el is not None else "0"
            rewatches = int(raw_rewatch) if raw_rewatch.isdigit() else 0

            raw_year = (year_el.text or "").strip() if year_el is not None else ""
            year_val: int | None = int(raw_year) if raw_year.isdigit() else None

            fav_val = (fav_el.text or "").strip() == "1" if fav_el is not None else False

            start_date = _clean_mal_date(start_el.text if start_el is not None else "")
            finish_date = _clean_mal_date(finish_el.text if finish_el is not None else "")
            if start_date and finish_date and finish_date < start_date:
                finish_date = ""

            try:
                entry = validate_anime_data(
                    title=title_el.text or "",
                    media_type=mtype,
                    genre=(genre_el.text or "") if genre_el is not None else "",
                    release_year=year_val,
                    total_episodes=total_episodes,
                    watched_episodes=watched_episodes,
                    status=status,
                    personal_rating=rating,
                    notes=(comments_el.text or "") if comments_el is not None else "",
                    is_favorite=fav_val,
                    rewatch_count=rewatches,
                    start_date=start_date,
                    finish_date=finish_date,
                )
                parsed_entries.append(entry)
            except ValidationError:
                continue

    return parsed_entries


def export_to_json(entries: list[Anime], output_path: Path) -> int:
    """Export library entries to a clean, portable JSON backup file."""
    if output_path.is_symlink():
        raise ValidationError("Refusing to write to a symbolic link.")

    payload: list[dict[str, Any]] = [
        {
            "title": entry.title,
            "media_type": entry.media_type.value,
            "genre": entry.genre,
            "release_year": entry.release_year,
            "total_episodes": entry.total_episodes,
            "watched_episodes": entry.watched_episodes,
            "status": entry.status.value,
            "personal_rating": entry.personal_rating,
            "notes": entry.notes,
            "is_favorite": entry.is_favorite,
            "rewatch_count": entry.rewatch_count,
            "start_date": entry.start_date,
            "finish_date": entry.finish_date,
        }
        for entry in entries
    ]
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(payload)


def sanitize_csv_cell(value: object) -> str:
    """Escape spreadsheet formula prefixes (=, +, -, @, tab, CR) per OWASP guidance."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_to_csv(entries: list[Anime], output_path: Path) -> int:
    """Export library entries to a formula-safe UTF-8 CSV file."""
    if output_path.is_symlink():
        raise ValidationError("Refusing to write to a symbolic link.")

    headers = [
        "Title",
        "Type",
        "Status",
        "Progress",
        "Total",
        "Rating",
        "Rewatches",
        "Favorite",
        "Year",
        "Genres",
        "Start Date",
        "Finish Date",
        "Notes",
    ]
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        for entry in entries:
            writer.writerow(
                [
                    sanitize_csv_cell(entry.title),
                    entry.media_type.value,
                    entry.status.value,
                    entry.watched_episodes,
                    entry.total_episodes if entry.total_episodes is not None else "",
                    entry.personal_rating if entry.personal_rating is not None else "",
                    entry.rewatch_count,
                    "Yes" if entry.is_favorite else "No",
                    entry.release_year if entry.release_year is not None else "",
                    sanitize_csv_cell(entry.genre),
                    entry.start_date,
                    entry.finish_date,
                    sanitize_csv_cell(entry.notes),
                ]
            )
    return len(entries)


def parse_json_backup(json_text: str) -> list[Anime]:
    """Parse and validate entries from a JSON backup string."""
    if len(json_text.encode("utf-8")) > MAX_IMPORT_BYTES:
        raise ValidationError("JSON file exceeds the 10 MiB import size limit.")

    try:
        data = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"Invalid JSON format: {exc}") from exc

    if not isinstance(data, list):
        raise ValidationError("JSON backup must contain a list of anime/manga entries.")

    entries: list[Anime] = []
    for raw in data:
        if not isinstance(raw, dict):
            continue
        try:
            entries.append(
                validate_anime_data(
                    title=str(raw.get("title") or ""),
                    media_type=str(raw.get("media_type") or MediaType.ANIME.value),
                    genre=str(raw.get("genre") or ""),
                    release_year=raw.get("release_year"),
                    total_episodes=raw.get("total_episodes"),
                    watched_episodes=raw.get("watched_episodes") or 0,
                    status=str(raw.get("status") or AnimeStatus.PLANNED.value),
                    personal_rating=raw.get("personal_rating"),
                    notes=str(raw.get("notes") or ""),
                    is_favorite=bool(raw.get("is_favorite", False)),
                    rewatch_count=raw.get("rewatch_count") or 0,
                    start_date=str(raw.get("start_date") or ""),
                    finish_date=str(raw.get("finish_date") or ""),
                )
            )
        except ValidationError:
            continue
    return entries


def import_from_file(file_path: Path) -> list[Anime]:
    """Load and parse a `.xml` (MAL) or `.json` backup file safely."""
    if file_path.is_symlink() or not file_path.is_file():
        raise ValidationError("Selected file could not be opened.")
    if file_path.stat().st_size > MAX_IMPORT_BYTES:
        raise ValidationError("Import file exceeds the 10 MiB size limit.")

    content = file_path.read_text(encoding="utf-8-sig")
    if file_path.suffix.lower() == ".json":
        return parse_json_backup(content)
    return parse_mal_xml(content)
