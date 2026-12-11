"""Online anime catalog client for discovering currently airing and released anime.

Uses AniList's public GraphQL endpoint without requiring an API key.
"""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

from PIL import Image, UnidentifiedImageError

ANILIST_GRAPHQL_URL = "https://graphql.anilist.co"
USER_AGENT = "AniTrack/1.0 (+https://github.com/WSrujan/AniTrack)"

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


class CatalogCategory(str, Enum):
    """Catalog filter modes for discovering anime."""

    AIRING = "Currently Airing"
    RELEASED = "Released Anime"

    @classmethod
    def values(cls) -> list[str]:
        """Return display names of catalog categories."""
        return [item.value for item in cls]


class CatalogSort(str, Enum):
    """Supported sort orders for the Discover catalog."""

    TRENDING = "Trending"
    POPULAR = "Most Popular"
    TOP_RATED = "Highest Rated"
    NEWEST = "Newest"

    @classmethod
    def values(cls) -> list[str]:
        """Return display names of catalog sort modes."""
        return [item.value for item in cls]


_SORT_MAPPING: dict[CatalogSort, list[str]] = {
    CatalogSort.TRENDING: ["TRENDING_DESC", "POPULARITY_DESC"],
    CatalogSort.POPULAR: ["POPULARITY_DESC"],
    CatalogSort.TOP_RATED: ["SCORE_DESC", "POPULARITY_DESC"],
    CatalogSort.NEWEST: ["START_DATE_DESC", "POPULARITY_DESC"],
}

_STATUS_MAPPING: dict[CatalogCategory, str] = {
    CatalogCategory.AIRING: "RELEASING",
    CatalogCategory.RELEASED: "FINISHED",
}

_CATALOG_QUERY = """
query DiscoverAnime(
  $page: Int,
  $perPage: Int,
  $status: MediaStatus,
  $sort: [MediaSort],
  $search: String
) {
  Page(page: $page, perPage: $perPage) {
    pageInfo {
      currentPage
      hasNextPage
    }
    media(
      type: ANIME,
      isAdult: false,
      status: $status,
      sort: $sort,
      search: $search
    ) {
      id
      title {
        english
        romaji
      }
      episodes
      seasonYear
      startDate {
        year
      }
      averageScore
      genres
      status
      description(asHtml: false)
      coverImage {
        large
      }
    }
  }
}
"""


class CatalogError(RuntimeError):
    """Raised when fetching the remote anime catalog fails."""


@dataclass(frozen=True)
class CatalogItem:
    """Represents a single anime returned from the online catalog."""

    external_id: int
    title: str
    genres: list[str]
    release_year: Optional[int]
    total_episodes: Optional[int]
    release_status: str
    community_score: Optional[float]
    cover_url: str
    synopsis: str

    @property
    def genres_text(self) -> str:
        """Return comma-separated genre string compatible with AniTrack's library."""
        return ", ".join(self.genres)

    @property
    def episodes_label(self) -> str:
        """Return human-readable episode count label."""
        if self.total_episodes is None:
            return "Ongoing (? eps)"
        unit = "ep" if self.total_episodes == 1 else "eps"
        return f"{self.total_episodes} {unit}"


def clean_synopsis(raw_text: Optional[str], max_length: int = 220) -> str:
    """Strip HTML tags/entities and truncate long synopses cleanly."""
    if not raw_text:
        return "No synopsis available."
    stripped = _HTML_TAG_RE.sub(" ", raw_text)
    unescaped = html.unescape(stripped)
    normalized = " ".join(unescaped.split())
    if len(normalized) <= max_length:
        return normalized
    return normalized[: max_length - 3].rstrip() + "..."


def parse_anilist_media(item: dict[str, Any]) -> CatalogItem:
    """Convert one AniList GraphQL media object into a CatalogItem."""
    title_obj = item.get("title") or {}
    title = (title_obj.get("english") or title_obj.get("romaji") or "Untitled").strip()

    year = item.get("seasonYear")
    if year is None:
        start_date = item.get("startDate") or {}
        year = start_date.get("year")

    raw_score = item.get("averageScore")
    community_score = round(float(raw_score) / 10.0, 1) if raw_score is not None else None

    raw_status = str(item.get("status") or "").upper()
    release_status = "Currently Airing" if raw_status == "RELEASING" else "Released"

    raw_episodes = item.get("episodes")
    total_episodes = int(raw_episodes) if isinstance(raw_episodes, int) and raw_episodes > 0 else None

    cover_obj = item.get("coverImage") or {}
    cover_url = str(cover_obj.get("large") or "").strip()

    genres = [str(g).strip() for g in (item.get("genres") or []) if str(g).strip()]

    return CatalogItem(
        external_id=int(item["id"]),
        title=title,
        genres=genres,
        release_year=int(year) if isinstance(year, int) else None,
        total_episodes=total_episodes,
        release_status=release_status,
        community_score=community_score,
        cover_url=cover_url,
        synopsis=clean_synopsis(item.get("description")),
    )


class AnimeCatalogClient:
    """Fetches currently airing and released anime from AniList GraphQL."""

    def __init__(self, endpoint: str = ANILIST_GRAPHQL_URL, timeout: float = 12.0) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def fetch_anime(
        self,
        *,
        category: CatalogCategory = CatalogCategory.AIRING,
        search_query: str = "",
        sort_by: CatalogSort = CatalogSort.TRENDING,
        page: int = 1,
        per_page: int = 18,
    ) -> tuple[list[CatalogItem], bool]:
        """Fetch a page of currently airing or released anime.

        Returns `(items, has_next_page)`.
        """
        clean_search = search_query.strip()
        sort_list = list(_SORT_MAPPING.get(sort_by, ["POPULARITY_DESC"]))
        if clean_search and "SEARCH_MATCH" not in sort_list:
            sort_list = ["SEARCH_MATCH", *sort_list]

        variables: dict[str, Any] = {
            "page": max(1, page),
            "perPage": max(1, min(per_page, 30)),
            "status": _STATUS_MAPPING[category],
            "sort": sort_list,
        }
        if clean_search:
            variables["search"] = clean_search

        payload = json.dumps({"query": _CATALOG_QUERY, "variables": variables}).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw_body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise CatalogError("Catalog service is temporarily rate-limited. Please wait a moment and retry.") from exc
            raise CatalogError(f"Catalog service returned HTTP {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise CatalogError(
                "Could not reach the anime catalog. Check your internet connection and try again."
            ) from exc

        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError as exc:
            raise CatalogError("Received invalid data from the anime catalog.") from exc

        if parsed.get("errors"):
            first_msg = parsed["errors"][0].get("message", "Unknown API error")
            raise CatalogError(f"Catalog query error: {first_msg}")

        page_data = (parsed.get("data") or {}).get("Page") or {}
        page_info = page_data.get("pageInfo") or {}
        media_list = page_data.get("media") or []

        items = [parse_anilist_media(entry) for entry in media_list]
        has_next = bool(page_info.get("hasNextPage", False))
        return items, has_next

    def fetch_image(self, url: str) -> Optional[Image.Image]:
        """Download and decode a remote cover image into a PIL Image, or None on error."""
        if not url:
            return None
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw_bytes = response.read()
            with Image.open(BytesIO(raw_bytes)) as img:
                return img.convert("RGB")
        except (urllib.error.URLError, TimeoutError, OSError, UnidentifiedImageError, ValueError):
            return None

    def download_cover_to_disk(
        self,
        *,
        cover_url: str,
        covers_dir: Path,
        external_id: int,
        title: str,
    ) -> str:
        """Download and save a cover image locally for offline library use."""
        if not cover_url:
            return ""
        covers_dir.mkdir(parents=True, exist_ok=True)
        slug = _SAFE_FILENAME_RE.sub("_", title.lower()).strip("_")[:40] or "anime"
        target_path = covers_dir / f"{external_id}_{slug}.jpg"
        if target_path.is_file():
            return str(target_path)

        img = self.fetch_image(cover_url)
        if img is None:
            return ""

        try:
            img.save(target_path, format="JPEG", quality=90)
            return str(target_path)
        except OSError:
            return ""
