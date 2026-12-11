"""Online anime catalog client for discovering currently airing and released anime.

Uses AniList's public GraphQL endpoint without requiring an API key.
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from enum import Enum
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

from PIL import Image, UnidentifiedImageError

from anitrack.models import MediaType

ANILIST_GRAPHQL_URL = "https://graphql.anilist.co"
USER_AGENT = "AniTrack/1.0 (+https://github.com/WSrujan/AniTrack)"
MAX_JSON_BYTES = 2 * 1024 * 1024  # 2 MiB upper bound on API responses
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MiB upper bound on remote cover images
MAX_SEARCH_LENGTH = 120

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def is_safe_https_url(url: str) -> bool:
    """Validate that a remote URL uses HTTPS and does not target local/private hosts."""
    if not url or any(ch.isspace() for ch in url):
        return False
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return False
    if parsed.username or parsed.password:
        return False
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname in {"localhost", "localhost.localdomain"}:
        return False
    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    except ValueError:
        pass
    return True


class _SafeHTTPSRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Rejects HTTP redirects to non-HTTPS or private/loopback addresses."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        if not is_safe_https_url(newurl):
            raise urllib.error.URLError("Blocked unsafe redirect target.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_SAFE_OPENER = urllib.request.build_opener(_SafeHTTPSRedirectHandler())


def _read_bounded(response: Any, max_bytes: int) -> bytes:
    """Read up to `max_bytes` from an HTTP response, raising ValueError if exceeded."""
    data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"Remote response exceeded {max_bytes} bytes limit.")
    return bytes(data)


class CatalogCategory(str, Enum):
    """Catalog filter modes for discovering anime and manga."""

    AIRING = "Airing / Publishing"
    RELEASED = "Released"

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
query DiscoverMedia(
  $page: Int,
  $perPage: Int,
  $mediaType: MediaType,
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
      type: $mediaType,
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
      chapters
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
    """Raised when fetching the remote anime/manga catalog fails."""


@dataclass(frozen=True)
class CatalogItem:
    """Represents a single anime or manga returned from the online catalog."""

    external_id: int
    title: str
    genres: list[str]
    release_year: Optional[int]
    total_episodes: Optional[int]
    release_status: str
    community_score: Optional[float]
    cover_url: str
    synopsis: str
    media_type: MediaType = MediaType.ANIME

    @property
    def genres_text(self) -> str:
        """Return comma-separated genre string compatible with AniTrack's library."""
        return ", ".join(self.genres)

    @property
    def episodes_label(self) -> str:
        """Return human-readable episode or chapter count label."""
        if self.media_type == MediaType.MANGA:
            if self.total_episodes is None:
                return "Ongoing (? ch)"
            return f"{self.total_episodes} ch"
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


def parse_anilist_media(item: dict[str, Any], *, media_type: MediaType = MediaType.ANIME) -> CatalogItem:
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
    if raw_status == "RELEASING":
        release_status = "Publishing" if media_type == MediaType.MANGA else "Currently Airing"
    else:
        release_status = "Released"

    raw_units = item.get("chapters") if media_type == MediaType.MANGA else item.get("episodes")
    total_episodes = int(raw_units) if isinstance(raw_units, int) and raw_units > 0 else None

    cover_obj = item.get("coverImage") or {}
    raw_cover_url = str(cover_obj.get("large") or "").strip()
    cover_url = raw_cover_url if is_safe_https_url(raw_cover_url) else ""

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
        media_type=media_type,
    )


class AnimeCatalogClient:
    """Fetches currently airing/publishing and released anime & manga from AniList GraphQL."""

    def __init__(self, endpoint: str = ANILIST_GRAPHQL_URL, timeout: float = 12.0) -> None:
        if not is_safe_https_url(endpoint):
            raise ValueError("Catalog endpoint must be a valid public HTTPS URL.")
        self.endpoint = endpoint
        self.timeout = timeout

    def fetch_anime(
        self,
        *,
        media_type: MediaType = MediaType.ANIME,
        category: CatalogCategory = CatalogCategory.AIRING,
        search_query: str = "",
        sort_by: CatalogSort = CatalogSort.TRENDING,
        page: int = 1,
        per_page: int = 18,
    ) -> tuple[list[CatalogItem], bool]:
        """Fetch a page of currently airing/publishing or released anime/manga.

        Returns `(items, has_next_page)`.
        """
        clean_search = " ".join(search_query.strip().split())[:MAX_SEARCH_LENGTH]
        sort_list = list(_SORT_MAPPING.get(sort_by, ["POPULARITY_DESC"]))
        if clean_search and "SEARCH_MATCH" not in sort_list:
            sort_list = ["SEARCH_MATCH", *sort_list]

        bounded_page = max(1, min(page, 1000))
        variables: dict[str, Any] = {
            "page": bounded_page,
            "perPage": max(1, min(per_page, 30)),
            "mediaType": "MANGA" if media_type == MediaType.MANGA else "ANIME",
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
            with _SAFE_OPENER.open(request, timeout=self.timeout) as response:
                raw_bytes = _read_bounded(response, MAX_JSON_BYTES)
                raw_body = raw_bytes.decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise CatalogError("Catalog service is temporarily rate-limited. Please wait a moment and retry.") from exc
            raise CatalogError(f"Catalog service returned HTTP {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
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

        items = [parse_anilist_media(entry, media_type=media_type) for entry in media_list]
        has_next = bool(page_info.get("hasNextPage", False))
        return items, has_next

    def fetch_image(self, url: str) -> Optional[Image.Image]:
        """Download and decode a remote cover image into a PIL Image, or None on error."""
        if not is_safe_https_url(url):
            return None
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with _SAFE_OPENER.open(request, timeout=self.timeout) as response:
                raw_bytes = _read_bounded(response, MAX_IMAGE_BYTES)
            with Image.open(BytesIO(raw_bytes)) as img:
                return img.convert("RGB")
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            UnidentifiedImageError,
            Image.DecompressionBombError,
            ValueError,
        ):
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
        if not is_safe_https_url(cover_url):
            return ""
        covers_dir.mkdir(parents=True, exist_ok=True)
        slug = _SAFE_FILENAME_RE.sub("_", title.lower()).strip("_")[:40] or "anime"
        target_path = (covers_dir / f"{int(external_id)}_{slug}.jpg").resolve()
        if not target_path.is_relative_to(covers_dir.resolve()):
            return ""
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
