"""Multi-source online catalog client for discovering currently airing/publishing and released anime & manga.

Aggregates public endpoints (AniList, Kitsu, Shikimori, and Jikan/MyAnimeList)
concurrently without requiring API keys, and deduplicates results across sources.
"""

from __future__ import annotations

import concurrent.futures
import html
import ipaddress
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from enum import Enum
from io import BytesIO
from pathlib import Path
from typing import Any, Optional

from PIL import Image, UnidentifiedImageError

from anitrack.models import MediaType

ANILIST_GRAPHQL_URL = "https://graphql.anilist.co"
KITSU_API_BASE = "https://kitsu.io/api/edge"
SHIKIMORI_GRAPHQL_URL = "https://shikimori.io/api/graphql"
SHIKIMORI_WEB_BASE = "https://shikimori.io"
JIKAN_API_BASE = "https://api.jikan.moe/v4"

USER_AGENT = "AniTrack/1.0 (+https://github.com/WSrujan/AniTrack)"
MAX_JSON_BYTES = 2 * 1024 * 1024  # 2 MiB upper bound on API responses
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MiB upper bound on remote cover images
MAX_SEARCH_LENGTH = 120

Image.MAX_IMAGE_PIXELS = 40_000_000

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_TITLE_NORM_RE = re.compile(r"[^a-z0-9]+")


class CatalogCategory(str, Enum):
    """Catalog filter modes for discovering anime and manga."""

    AIRING = "Airing / Publishing"
    RELEASED = "Released"
    TOP_RANKED = "Top Ranked"
    SEASONAL = "Seasonal"

    @classmethod
    def values(cls) -> list[str]:
        """Return display names of catalog categories."""
        return [item.value for item in cls]


class AnimeSeason(str, Enum):
    """AniList / MAL anime seasons."""

    WINTER = "Winter"
    SPRING = "Spring"
    SUMMER = "Summer"
    FALL = "Fall"

    @classmethod
    def values(cls) -> list[str]:
        """Return display names of seasons."""
        return [item.value for item in cls]


CATALOG_GENRES: tuple[str, ...] = (
    "All Genres",
    "Action",
    "Adventure",
    "Comedy",
    "Drama",
    "Fantasy",
    "Horror",
    "Mystery",
    "Psychological",
    "Romance",
    "Sci-Fi",
    "Slice of Life",
    "Sports",
    "Supernatural",
    "Thriller",
)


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


_ANILIST_SORT_MAPPING: dict[CatalogSort, list[str]] = {
    CatalogSort.TRENDING: ["TRENDING_DESC", "POPULARITY_DESC"],
    CatalogSort.POPULAR: ["POPULARITY_DESC"],
    CatalogSort.TOP_RATED: ["SCORE_DESC", "POPULARITY_DESC"],
    CatalogSort.NEWEST: ["START_DATE_DESC", "POPULARITY_DESC"],
}

_KITSU_SORT_MAPPING: dict[CatalogSort, str] = {
    CatalogSort.TRENDING: "-userCount",
    CatalogSort.POPULAR: "-userCount",
    CatalogSort.TOP_RATED: "-averageRating",
    CatalogSort.NEWEST: "-startDate",
}

_SHIKIMORI_SORT_MAPPING: dict[CatalogSort, str] = {
    CatalogSort.TRENDING: "popularity",
    CatalogSort.POPULAR: "popularity",
    CatalogSort.TOP_RATED: "ranked",
    CatalogSort.NEWEST: "aired_on",
}

_JIKAN_SORT_MAPPING: dict[CatalogSort, tuple[str, str]] = {
    CatalogSort.TRENDING: ("members", "desc"),
    CatalogSort.POPULAR: ("popularity", "asc"),
    CatalogSort.TOP_RATED: ("score", "desc"),
    CatalogSort.NEWEST: ("start_date", "desc"),
}

_ANILIST_STATUS_MAPPING: dict[CatalogCategory, Optional[str]] = {
    CatalogCategory.AIRING: "RELEASING",
    CatalogCategory.RELEASED: "FINISHED",
    CatalogCategory.TOP_RANKED: None,
    CatalogCategory.SEASONAL: None,
}

_ANILIST_QUERY = """
query DiscoverMedia(
  $page: Int,
  $perPage: Int,
  $mediaType: MediaType,
  $status: MediaStatus,
  $sort: [MediaSort],
  $search: String,
  $genres: [String],
  $season: MediaSeason,
  $seasonYear: Int,
  $idMalIn: [Int]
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
      search: $search,
      genre_in: $genres,
      season: $season,
      seasonYear: $seasonYear,
      idMal_in: $idMalIn
    ) {
      id
      idMal
      type
      format
      title {
        english
        romaji
      }
      episodes
      chapters
      season
      seasonYear
      startDate {
        year
      }
      averageScore
      popularity
      genres
      status
      nextAiringEpisode {
        episode
        airingAt
      }
      studios(isMain: true) {
        nodes {
          name
        }
      }
      staff(perPage: 2, sort: RELEVANCE) {
        nodes {
          name {
            full
          }
        }
      }
      description(asHtml: false)
      coverImage {
        large
      }
    }
  }
}
"""

_ANILIST_REC_QUERY = """
query MediaRecommendations($search: String, $mediaType: MediaType) {
  Media(search: $search, type: $mediaType, isAdult: false) {
    id
    recommendations(perPage: 6, sort: RATING_DESC) {
      nodes {
        mediaRecommendation {
          id
          idMal
          type
          format
          title {
            english
            romaji
          }
          episodes
          chapters
          season
          seasonYear
          startDate {
            year
          }
          averageScore
          popularity
          genres
          status
          nextAiringEpisode {
            episode
            airingAt
          }
          studios(isMain: true) {
            nodes {
              name
            }
          }
          staff(perPage: 2, sort: RELEVANCE) {
            nodes {
              name {
                full
              }
            }
          }
          description(asHtml: false)
          coverImage {
            large
          }
        }
      }
    }
  }
}
"""

_SHIKIMORI_ANIME_QUERY = """
query ShikimoriAnimes($page: Int, $limit: Int, $status: AnimeStatusString, $order: OrderEnum, $search: String) {
  animes(page: $page, limit: $limit, status: $status, order: $order, search: $search, censored: true) {
    id
    name
    english
    episodes
    airedOn { year }
    score
    status
    kind
    genres { name }
    studios { name }
    poster { mainUrl }
  }
}
"""

_SHIKIMORI_MANGA_QUERY = """
query ShikimoriMangas($page: Int, $limit: Int, $status: MangaStatusString, $order: OrderEnum, $search: String) {
  mangas(page: $page, limit: $limit, status: $status, order: $order, search: $search, censored: true) {
    id
    name
    english
    chapters
    airedOn { year }
    score
    status
    kind
    genres { name }
    poster { mainUrl }
  }
}
"""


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
    if (
        not hostname
        or hostname in {"localhost", "localhost.localdomain"}
        or hostname.endswith((".local", ".internal", ".localhost"))
    ):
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


_SSL_CONTEXT = ssl.create_default_context()
_SAFE_OPENER = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=_SSL_CONTEXT),
    _SafeHTTPSRedirectHandler(),
)


def _read_bounded(response: Any, max_bytes: int) -> bytes:
    """Read up to `max_bytes` from an HTTP response, raising ValueError if exceeded."""
    data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"Remote response exceeded {max_bytes} bytes limit.")
    return bytes(data)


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
    sources: tuple[str, ...] = ("AniList",)
    full_synopsis: str = ""
    format_type: str = ""
    season: str = ""
    studios_or_authors: str = ""
    popularity: Optional[int] = None
    recommendation_reason: str = ""
    mal_id: Optional[int] = None
    aliases: tuple[str, ...] = ()
    rank: Optional[int] = None
    next_airing_episode: Optional[int] = None
    next_airing_at: Optional[int] = None

    @property
    def airing_countdown_label(self) -> str:
        """Return a human-readable countdown string for the next airing episode, or ''."""
        if self.next_airing_episode is None or self.next_airing_at is None:
            return ""
        remaining = int(self.next_airing_at - time.time())
        if remaining <= 0:
            return f"Ep {self.next_airing_episode} airing soon"
        days, rem = divmod(remaining, 86400)
        hours = rem // 3600
        if days > 0:
            return f"Ep {self.next_airing_episode} in {days}d {hours}h"
        minutes = (rem % 3600) // 60
        if hours > 0:
            return f"Ep {self.next_airing_episode} in {hours}h {minutes}m"
        return f"Ep {self.next_airing_episode} in {max(1, minutes)}m"

    @property
    def unique_key(self) -> tuple[MediaType, str]:
        """Return a stable deduplication/UI key `(media_type, mal_id_or_normalized_title)`."""
        if self.mal_id is not None:
            return (self.media_type, f"mal:{self.mal_id}")
        return (self.media_type, normalize_title_key(self.title) or str(self.external_id))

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


def normalize_title_key(title: str) -> str:
    """Normalize a title for cross-source deduplication."""
    return _TITLE_NORM_RE.sub(" ", title.lower()).strip()


def clean_synopsis(raw_text: Optional[str], max_length: int = 220) -> str:
    """Strip HTML tags/entities and truncate long synopses cleanly."""
    if not raw_text:
        return ""
    stripped = _HTML_TAG_RE.sub(" ", raw_text)
    unescaped = html.unescape(stripped)
    normalized = " ".join(unescaped.split())
    if not normalized:
        return ""
    if len(normalized) <= max_length:
        return normalized
    return normalized[: max_length - 3].rstrip() + "..."


def _unique_aliases(*candidates: Optional[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in candidates:
        if not raw:
            continue
        cleaned = str(raw).strip()
        norm = normalize_title_key(cleaned)
        if cleaned and norm and norm not in seen:
            seen.add(norm)
            ordered.append(cleaned)
    return tuple(ordered)


def _extract_year(date_str: Optional[str]) -> Optional[int]:
    if not date_str or len(date_str) < 4:
        return None
    try:
        year = int(date_str[:4])
        return year if 1917 <= year <= 2100 else None
    except ValueError:
        return None


def _format_label(raw_format: Optional[str]) -> str:
    if not raw_format:
        return ""
    cleaned = str(raw_format).replace("_", " ").strip()
    if cleaned.upper() in {"TV", "OVA", "ONA", "SPECIAL"}:
        return cleaned.upper()
    return cleaned.title()


def parse_anilist_media(item: dict[str, Any], *, media_type: MediaType = MediaType.ANIME) -> CatalogItem:
    """Convert one AniList GraphQL media object into a CatalogItem."""
    raw_type = str(item.get("type") or "").upper()
    resolved_type = MediaType.MANGA if raw_type == "MANGA" else (MediaType.ANIME if raw_type == "ANIME" else media_type)

    title_obj = item.get("title") or {}
    eng_title = str(title_obj.get("english") or "").strip()
    rom_title = str(title_obj.get("romaji") or "").strip()
    title = eng_title or rom_title or "Untitled"
    aliases = _unique_aliases(title, eng_title, rom_title)

    raw_mal = item.get("idMal")
    mal_id = int(raw_mal) if isinstance(raw_mal, int) and raw_mal > 0 else None

    year = item.get("seasonYear")
    if year is None:
        start_date = item.get("startDate") or {}
        year = start_date.get("year")

    raw_season = str(item.get("season") or "").strip().title()
    season_label = f"{raw_season} {year}".strip() if raw_season and year else raw_season

    raw_score = item.get("averageScore")
    community_score = round(float(raw_score) / 10.0, 1) if raw_score is not None else None

    raw_status = str(item.get("status") or "").upper()
    if raw_status == "RELEASING":
        release_status = "Publishing" if resolved_type == MediaType.MANGA else "Currently Airing"
    else:
        release_status = "Released"

    raw_units = item.get("chapters") if resolved_type == MediaType.MANGA else item.get("episodes")
    total_episodes = int(raw_units) if isinstance(raw_units, int) and raw_units > 0 else None

    cover_obj = item.get("coverImage") or {}
    raw_cover_url = str(cover_obj.get("large") or "").strip()
    cover_url = raw_cover_url if is_safe_https_url(raw_cover_url) else ""

    genres = [str(g).strip() for g in (item.get("genres") or []) if str(g).strip()]

    creators: list[str] = []
    if resolved_type == MediaType.ANIME:
        studio_nodes = ((item.get("studios") or {}).get("nodes") or [])
        creators = [str(s.get("name", "")).strip() for s in studio_nodes if s and s.get("name")]
    if not creators:
        staff_nodes = ((item.get("staff") or {}).get("nodes") or [])
        creators = [
            str((s.get("name") or {}).get("full", "")).strip()
            for s in staff_nodes
            if s and (s.get("name") or {}).get("full")
        ]

    raw_desc = item.get("description")
    short_syn = clean_synopsis(raw_desc, max_length=200)
    full_syn = clean_synopsis(raw_desc, max_length=2500)
    raw_pop = item.get("popularity")

    next_ep_obj = item.get("nextAiringEpisode") or {}
    raw_next_ep = next_ep_obj.get("episode") if isinstance(next_ep_obj, dict) else None
    raw_airing_at = next_ep_obj.get("airingAt") if isinstance(next_ep_obj, dict) else None
    next_ep = int(raw_next_ep) if isinstance(raw_next_ep, int) and raw_next_ep > 0 else None
    next_at = int(raw_airing_at) if isinstance(raw_airing_at, int) and raw_airing_at > 0 else None

    return CatalogItem(
        external_id=int(item["id"]),
        title=title,
        genres=genres,
        release_year=int(year) if isinstance(year, int) else None,
        total_episodes=total_episodes,
        release_status=release_status,
        community_score=community_score,
        cover_url=cover_url,
        synopsis=short_syn,
        media_type=resolved_type,
        sources=("AniList",),
        full_synopsis=full_syn,
        format_type=_format_label(item.get("format")),
        season=season_label,
        studios_or_authors=", ".join(creators[:3]),
        popularity=int(raw_pop) if isinstance(raw_pop, int) else None,
        mal_id=mal_id,
        aliases=aliases,
        next_airing_episode=next_ep,
        next_airing_at=next_at,
    )


def parse_kitsu_media(
    item: dict[str, Any],
    *,
    genres_by_id: Optional[dict[str, str]] = None,
    media_type: MediaType = MediaType.ANIME,
) -> CatalogItem:
    """Convert one Kitsu JSON:API resource object into a CatalogItem."""
    attrs = item.get("attributes") or {}
    titles = attrs.get("titles") or {}
    en_title = titles.get("en") or titles.get("en_us")
    canon_title = attrs.get("canonicalTitle")
    romaji_title = titles.get("en_jp")
    title = str(en_title or canon_title or romaji_title or "Untitled").strip()
    aliases = _unique_aliases(title, en_title, canon_title, romaji_title)

    raw_status = str(attrs.get("status") or "").lower()
    if raw_status == "current":
        release_status = "Publishing" if media_type == MediaType.MANGA else "Currently Airing"
    else:
        release_status = "Released"

    raw_units = attrs.get("chapterCount") if media_type == MediaType.MANGA else attrs.get("episodeCount")
    total_episodes = int(raw_units) if isinstance(raw_units, int) and raw_units > 0 else None

    raw_rating = attrs.get("averageRating")
    community_score: Optional[float] = None
    if raw_rating is not None:
        try:
            community_score = round(float(raw_rating) / 10.0, 1)
        except (TypeError, ValueError):
            community_score = None

    poster = attrs.get("posterImage") or {}
    raw_cover = str(poster.get("medium") or poster.get("large") or poster.get("small") or "").strip()
    cover_url = raw_cover if is_safe_https_url(raw_cover) else ""

    genres: list[str] = []
    if genres_by_id:
        rel_data = ((item.get("relationships") or {}).get("genres") or {}).get("data") or []
        for g_ref in rel_data:
            g_name = genres_by_id.get(str(g_ref.get("id", "")))
            if g_name:
                genres.append(g_name)

    return CatalogItem(
        external_id=int(item["id"]),
        title=title,
        genres=genres,
        release_year=_extract_year(attrs.get("startDate")),
        total_episodes=total_episodes,
        release_status=release_status,
        community_score=community_score,
        cover_url=cover_url,
        synopsis=clean_synopsis(attrs.get("synopsis"), max_length=200),
        media_type=media_type,
        sources=("Kitsu",),
        full_synopsis=clean_synopsis(attrs.get("synopsis"), max_length=2500),
        format_type=_format_label(attrs.get("subtype")),
        popularity=int(attrs["userCount"]) if isinstance(attrs.get("userCount"), int) else None,
        aliases=aliases,
    )


def parse_shikimori_media(item: dict[str, Any], *, media_type: MediaType = MediaType.ANIME) -> CatalogItem:
    """Convert one Shikimori REST or GraphQL entry into a CatalogItem."""
    eng_title = str(item.get("english") or "").strip()
    rom_title = str(item.get("name") or "").strip()
    title = eng_title or rom_title or "Untitled"
    aliases = _unique_aliases(title, eng_title, rom_title)

    raw_status = str(item.get("status") or "").lower()
    if raw_status == "ongoing":
        release_status = "Publishing" if media_type == MediaType.MANGA else "Currently Airing"
    else:
        release_status = "Released"

    raw_units = item.get("chapters") if media_type == MediaType.MANGA else item.get("episodes")
    total_episodes = int(raw_units) if isinstance(raw_units, int) and raw_units > 0 else None

    community_score: Optional[float] = None
    raw_score = item.get("score")
    if raw_score is not None:
        try:
            parsed_score = float(raw_score)
            if parsed_score > 0:
                community_score = round(parsed_score, 1)
        except (TypeError, ValueError):
            community_score = None

    # Support both GraphQL `poster.mainUrl` and legacy REST `image.original`.
    cover_url = ""
    poster_obj = item.get("poster") or {}
    main_url = str(poster_obj.get("mainUrl") or "").strip()
    if is_safe_https_url(main_url):
        cover_url = main_url
    else:
        img_obj = item.get("image") or {}
        rel_img = str(img_obj.get("original") or img_obj.get("preview") or "").strip()
        if rel_img.startswith("/"):
            candidate = f"{SHIKIMORI_WEB_BASE}{rel_img}"
            if is_safe_https_url(candidate):
                cover_url = candidate
        elif is_safe_https_url(rel_img):
            cover_url = rel_img

    aired_on = item.get("airedOn") or {}
    year = aired_on.get("year") if isinstance(aired_on, dict) else _extract_year(item.get("aired_on"))

    genres = [
        str(g.get("name", "")).strip()
        for g in (item.get("genres") or [])
        if isinstance(g, dict) and g.get("name")
    ]
    studios = [
        str(s.get("name", "")).strip()
        for s in (item.get("studios") or [])
        if isinstance(s, dict) and s.get("name")
    ]
    mal_id = int(item["id"])

    return CatalogItem(
        external_id=mal_id,
        title=title,
        genres=genres,
        release_year=int(year) if isinstance(year, int) else None,
        total_episodes=total_episodes,
        release_status=release_status,
        community_score=community_score,
        cover_url=cover_url,
        synopsis="",
        media_type=media_type,
        sources=("Shikimori",),
        format_type=_format_label(item.get("kind")),
        studios_or_authors=", ".join(studios[:3]),
        mal_id=mal_id,
        aliases=aliases,
    )


def parse_jikan_media(item: dict[str, Any], *, media_type: MediaType = MediaType.ANIME) -> CatalogItem:
    """Convert one Jikan (MyAnimeList) v4 media object into a CatalogItem."""
    eng_title = str(item.get("title_english") or "").strip()
    rom_title = str(item.get("title") or "").strip()
    title = eng_title or rom_title or "Untitled"
    aliases = _unique_aliases(title, eng_title, rom_title)

    raw_status = str(item.get("status") or "").lower()
    if "airing" in raw_status or "publishing" in raw_status:
        release_status = "Publishing" if media_type == MediaType.MANGA else "Currently Airing"
    else:
        release_status = "Released"

    raw_units = item.get("chapters") if media_type == MediaType.MANGA else item.get("episodes")
    total_episodes = int(raw_units) if isinstance(raw_units, int) and raw_units > 0 else None

    year = item.get("year")
    if year is None:
        aired = item.get("aired") or item.get("published") or {}
        year = _extract_year(aired.get("from"))

    raw_score = item.get("score")
    community_score: Optional[float] = None
    if raw_score is not None:
        try:
            community_score = round(float(raw_score), 1)
        except (TypeError, ValueError):
            community_score = None

    images = (item.get("images") or {}).get("jpg") or {}
    raw_cover = str(images.get("large_image_url") or images.get("image_url") or "").strip()
    cover_url = raw_cover if is_safe_https_url(raw_cover) else ""

    genres = [str(g.get("name", "")).strip() for g in (item.get("genres") or []) if g.get("name")]

    creators_raw = item.get("studios") if media_type == MediaType.ANIME else item.get("authors")
    creators = [str(c.get("name", "")).strip() for c in (creators_raw or []) if c and c.get("name")]
    mal_id = int(item["mal_id"])

    return CatalogItem(
        external_id=mal_id,
        title=title,
        genres=genres,
        release_year=int(year) if isinstance(year, int) else None,
        total_episodes=total_episodes,
        release_status=release_status,
        community_score=community_score,
        cover_url=cover_url,
        synopsis=clean_synopsis(item.get("synopsis"), max_length=200),
        media_type=media_type,
        sources=("MAL",),
        full_synopsis=clean_synopsis(item.get("synopsis"), max_length=2500),
        format_type=_format_label(item.get("type")),
        studios_or_authors=", ".join(creators[:3]),
        popularity=int(item["members"]) if isinstance(item.get("members"), int) else None,
        mal_id=mal_id,
        aliases=aliases,
    )


def deduplicate_catalog_items(items: list[CatalogItem]) -> list[CatalogItem]:
    """Deduplicate catalog entries across sources by MAL ID and all title aliases."""
    merged: list[CatalogItem] = []
    mal_index: dict[tuple[MediaType, int], int] = {}
    alias_index: dict[tuple[MediaType, str], int] = {}

    for item in items:
        match_idx: Optional[int] = None
        if item.mal_id is not None:
            match_idx = mal_index.get((item.media_type, item.mal_id))

        candidate_aliases = item.aliases or _unique_aliases(item.title)
        if match_idx is None:
            for alias in candidate_aliases:
                norm = normalize_title_key(alias)
                if norm and (item.media_type, norm) in alias_index:
                    match_idx = alias_index[(item.media_type, norm)]
                    break

        if match_idx is None:
            idx = len(merged)
            merged.append(item)
            if item.mal_id is not None:
                mal_index[(item.media_type, item.mal_id)] = idx
            for alias in candidate_aliases:
                norm = normalize_title_key(alias)
                if norm:
                    alias_index[(item.media_type, norm)] = idx
            continue

        existing = merged[match_idx]
        combined_sources = tuple(dict.fromkeys([*existing.sources, *item.sources]))
        combined_aliases = _unique_aliases(existing.title, *existing.aliases, item.title, *candidate_aliases)
        merged_mal_id = existing.mal_id if existing.mal_id is not None else item.mal_id
        merged_genres = existing.genres if existing.genres else item.genres
        merged_year = existing.release_year if existing.release_year is not None else item.release_year
        merged_total = existing.total_episodes if existing.total_episodes is not None else item.total_episodes
        merged_score = existing.community_score if existing.community_score is not None else item.community_score
        merged_cover = existing.cover_url if existing.cover_url else item.cover_url
        merged_synopsis = existing.synopsis or item.synopsis
        merged_full_synopsis = existing.full_synopsis or item.full_synopsis
        merged_format = existing.format_type or item.format_type
        merged_season = existing.season or item.season
        merged_creators = existing.studios_or_authors or item.studios_or_authors
        merged_pop = existing.popularity if existing.popularity is not None else item.popularity
        merged_reason = existing.recommendation_reason or item.recommendation_reason
        merged_next_ep = (
            existing.next_airing_episode
            if existing.next_airing_episode is not None
            else item.next_airing_episode
        )
        merged_next_at = (
            existing.next_airing_at
            if existing.next_airing_at is not None
            else item.next_airing_at
        )

        merged[match_idx] = replace(
            existing,
            genres=merged_genres,
            release_year=merged_year,
            total_episodes=merged_total,
            community_score=merged_score,
            cover_url=merged_cover,
            synopsis=merged_synopsis,
            full_synopsis=merged_full_synopsis,
            format_type=merged_format,
            season=merged_season,
            studios_or_authors=merged_creators,
            popularity=merged_pop,
            recommendation_reason=merged_reason,
            mal_id=merged_mal_id,
            aliases=combined_aliases,
            sources=combined_sources,
            next_airing_episode=merged_next_ep,
            next_airing_at=merged_next_at,
        )

        if merged_mal_id is not None:
            mal_index[(item.media_type, merged_mal_id)] = match_idx
        for alias in combined_aliases:
            norm = normalize_title_key(alias)
            if norm:
                alias_index[(item.media_type, norm)] = match_idx

    return merged


class AnimeCatalogClient:
    """Aggregates anime & manga across multiple sources with TTL caching and deduplication."""

    CACHE_TTL_SECONDS = 300.0
    MAX_CACHE_ENTRIES = 40

    def __init__(self, endpoint: str = ANILIST_GRAPHQL_URL, timeout: float = 10.0) -> None:
        if not is_safe_https_url(endpoint):
            raise ValueError("Catalog endpoint must be a valid public HTTPS URL.")
        self.endpoint = endpoint
        self.timeout = timeout
        self.last_active_sources: list[str] = []
        self._response_cache: dict[tuple[Any, ...], tuple[float, list[CatalogItem], bool, list[str]]] = {}

    def _get_json(self, url: str, *, accept: str = "application/json", timeout: Optional[float] = None) -> Any:
        if not is_safe_https_url(url):
            raise CatalogError("Blocked unsafe catalog URL.")
        req = urllib.request.Request(
            url,
            headers={"Accept": accept, "User-Agent": USER_AGENT},
            method="GET",
        )
        with _SAFE_OPENER.open(req, timeout=timeout or self.timeout) as response:
            raw_bytes = _read_bounded(response, MAX_JSON_BYTES)
            return json.loads(raw_bytes.decode("utf-8"))

    def _fetch_anilist(
        self,
        *,
        media_type: MediaType,
        category: CatalogCategory,
        search_query: str,
        sort_by: CatalogSort,
        page: int,
        per_page: int,
        genre: str = "",
        season: Optional[AnimeSeason] = None,
        season_year: Optional[int] = None,
    ) -> tuple[list[CatalogItem], bool]:
        effective_sort = CatalogSort.TOP_RATED if category == CatalogCategory.TOP_RANKED else sort_by
        sort_list = list(_ANILIST_SORT_MAPPING.get(effective_sort, ["POPULARITY_DESC"]))
        if search_query and "SEARCH_MATCH" not in sort_list:
            sort_list = ["SEARCH_MATCH", *sort_list]

        variables: dict[str, Any] = {
            "page": page,
            "perPage": per_page,
            "mediaType": "MANGA" if media_type == MediaType.MANGA else "ANIME",
            "sort": sort_list,
        }
        status_val = _ANILIST_STATUS_MAPPING.get(category)
        if status_val is not None:
            variables["status"] = status_val
        if search_query:
            variables["search"] = search_query
        if genre and genre != "All Genres":
            variables["genres"] = [genre]
        if category == CatalogCategory.SEASONAL and media_type == MediaType.ANIME:
            if season is not None:
                variables["season"] = season.value.upper()
            if season_year is not None:
                variables["seasonYear"] = season_year

        payload = json.dumps({"query": _ANILIST_QUERY, "variables": variables}).encode("utf-8")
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

        with _SAFE_OPENER.open(request, timeout=self.timeout) as response:
            raw_bytes = _read_bounded(response, MAX_JSON_BYTES)
            parsed = json.loads(raw_bytes.decode("utf-8"))

        if parsed.get("errors"):
            first_msg = parsed["errors"][0].get("message", "Unknown API error")
            raise CatalogError(f"AniList query error: {first_msg}")

        page_data = (parsed.get("data") or {}).get("Page") or {}
        page_info = page_data.get("pageInfo") or {}
        media_list = page_data.get("media") or []

        items = [parse_anilist_media(entry, media_type=media_type) for entry in media_list]
        return items, bool(page_info.get("hasNextPage", False))

    def _fetch_kitsu(
        self,
        *,
        media_type: MediaType,
        category: CatalogCategory,
        search_query: str,
        sort_by: CatalogSort,
        page: int,
        per_page: int,
        genre: str = "",
        season: Optional[AnimeSeason] = None,
        season_year: Optional[int] = None,
    ) -> tuple[list[CatalogItem], bool]:
        resource = "manga" if media_type == MediaType.MANGA else "anime"
        offset = (page - 1) * per_page
        effective_sort = CatalogSort.TOP_RATED if category == CatalogCategory.TOP_RANKED else sort_by
        params: dict[str, str | int] = {
            "page[limit]": per_page,
            "page[offset]": offset,
            "include": "genres",
        }
        if category == CatalogCategory.AIRING:
            params["filter[status]"] = "current"
        elif category == CatalogCategory.RELEASED:
            params["filter[status]"] = "finished"
        elif category == CatalogCategory.SEASONAL:
            if season is not None:
                params["filter[season]"] = season.value.lower()
            if season_year is not None:
                params["filter[seasonYear]"] = season_year

        if genre and genre != "All Genres":
            params["filter[genres]"] = genre.lower()
        if search_query:
            params["filter[text]"] = search_query
        else:
            params["sort"] = _KITSU_SORT_MAPPING.get(effective_sort, "-userCount")

        url = f"{KITSU_API_BASE}/{resource}?{urllib.parse.urlencode(params)}"
        parsed = self._get_json(url, accept="application/vnd.api+json")
        genres_by_id: dict[str, str] = {}
        for inc in parsed.get("included") or []:
            if inc.get("type") == "genres":
                name = (inc.get("attributes") or {}).get("name")
                if name:
                    genres_by_id[str(inc["id"])] = str(name)

        data_list = parsed.get("data") or []
        items = [
            parse_kitsu_media(entry, genres_by_id=genres_by_id, media_type=media_type)
            for entry in data_list
        ]
        has_next = bool((parsed.get("links") or {}).get("next"))
        return items, has_next

    def _fetch_shikimori(
        self,
        *,
        media_type: MediaType,
        category: CatalogCategory,
        search_query: str,
        sort_by: CatalogSort,
        page: int,
        per_page: int,
        genre: str = "",
        season: Optional[AnimeSeason] = None,
        season_year: Optional[int] = None,
    ) -> tuple[list[CatalogItem], bool]:
        if genre and genre != "All Genres":
            return [], False
        if category == CatalogCategory.SEASONAL:
            return [], False
        is_manga = media_type == MediaType.MANGA
        effective_sort = CatalogSort.TOP_RATED if category == CatalogCategory.TOP_RANKED else sort_by
        variables: dict[str, Any] = {
            "page": page,
            "limit": per_page,
            "order": _SHIKIMORI_SORT_MAPPING.get(effective_sort, "popularity"),
        }
        if category == CatalogCategory.AIRING:
            variables["status"] = "ongoing"
        elif category == CatalogCategory.RELEASED:
            variables["status"] = "released"
        if search_query:
            variables["search"] = search_query

        query = _SHIKIMORI_MANGA_QUERY if is_manga else _SHIKIMORI_ANIME_QUERY
        payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
        req = urllib.request.Request(
            SHIKIMORI_GRAPHQL_URL,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        with _SAFE_OPENER.open(req, timeout=self.timeout) as response:
            raw_bytes = _read_bounded(response, MAX_JSON_BYTES)
            parsed = json.loads(raw_bytes.decode("utf-8"))

        data_key = "mangas" if is_manga else "animes"
        data_list = (parsed.get("data") or {}).get(data_key) or []
        items = [parse_shikimori_media(entry, media_type=media_type) for entry in data_list]
        return items, len(items) >= per_page

    def _enrich_missing_metadata(self, items: list[CatalogItem]) -> list[CatalogItem]:
        """Batch-enrich items lacking English synopses via AniList `idMal_in` lookup."""
        if self.endpoint != ANILIST_GRAPHQL_URL:
            return items

        enriched_items = list(items)
        for mtype in (MediaType.ANIME, MediaType.MANGA):
            missing_mal_ids = [
                item.mal_id
                for item in enriched_items
                if item.media_type == mtype and item.mal_id is not None and not item.synopsis
            ]
            if not missing_mal_ids:
                continue
            try:
                variables = {
                    "page": 1,
                    "perPage": min(len(missing_mal_ids), 25),
                    "mediaType": "MANGA" if mtype == MediaType.MANGA else "ANIME",
                    "idMalIn": missing_mal_ids[:25],
                }
                payload = json.dumps({"query": _ANILIST_QUERY, "variables": variables}).encode("utf-8")
                req = urllib.request.Request(
                    self.endpoint,
                    data=payload,
                    headers={
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                        "User-Agent": USER_AGENT,
                    },
                    method="POST",
                )
                with _SAFE_OPENER.open(req, timeout=min(self.timeout, 6.0)) as resp:
                    parsed = json.loads(_read_bounded(resp, MAX_JSON_BYTES).decode("utf-8"))
                media_list = ((parsed.get("data") or {}).get("Page") or {}).get("media") or []
                if media_list:
                    ani_items = [parse_anilist_media(entry, media_type=mtype) for entry in media_list]
                    enriched_items = deduplicate_catalog_items([*enriched_items, *ani_items])
            except Exception:
                continue

        return enriched_items

    def _fetch_jikan(
        self,
        *,
        media_type: MediaType,
        category: CatalogCategory,
        search_query: str,
        sort_by: CatalogSort,
        page: int,
        per_page: int,
        genre: str = "",
        season: Optional[AnimeSeason] = None,
        season_year: Optional[int] = None,
    ) -> tuple[list[CatalogItem], bool]:
        if genre and genre != "All Genres":
            return [], False
        resource = "manga" if media_type == MediaType.MANGA else "anime"
        effective_sort = CatalogSort.TOP_RATED if category == CatalogCategory.TOP_RANKED else sort_by
        order_by, sort_dir = _JIKAN_SORT_MAPPING.get(effective_sort, ("members", "desc"))
        params: dict[str, str | int] = {
            "order_by": order_by,
            "sort": sort_dir,
            "page": page,
            "limit": per_page,
            "sfw": "true",
        }
        if category == CatalogCategory.AIRING:
            params["status"] = "publishing" if media_type == MediaType.MANGA else "airing"
        elif category == CatalogCategory.RELEASED:
            params["status"] = "complete"

        if category == CatalogCategory.SEASONAL and media_type == MediaType.ANIME and season and season_year:
            url = (
                f"{JIKAN_API_BASE}/seasons/{int(season_year)}/{season.value.lower()}"
                f"?{urllib.parse.urlencode({'page': page, 'limit': per_page, 'sfw': 'true'})}"
            )
        else:
            if search_query:
                params["q"] = search_query
            url = f"{JIKAN_API_BASE}/{resource}?{urllib.parse.urlencode(params)}"
        parsed = self._get_json(url, timeout=min(self.timeout, 4.5))
        data_list = parsed.get("data") or []
        items = [parse_jikan_media(entry, media_type=media_type) for entry in data_list]
        has_next = bool((parsed.get("pagination") or {}).get("has_next_page", False))
        return items, has_next

    def fetch_anime(
        self,
        *,
        media_type: MediaType = MediaType.ANIME,
        category: CatalogCategory = CatalogCategory.AIRING,
        search_query: str = "",
        sort_by: CatalogSort = CatalogSort.TRENDING,
        page: int = 1,
        per_page: int = 16,
        genre: str = "",
        season: Optional[AnimeSeason] = None,
        season_year: Optional[int] = None,
    ) -> tuple[list[CatalogItem], bool]:
        """Fetch and deduplicate anime/manga concurrently across all available sources.

        Returns `(deduplicated_items, has_next_page)`.
        """
        clean_search = " ".join(search_query.strip().split())[:MAX_SEARCH_LENGTH]
        clean_genre = genre.strip() if genre and genre != "All Genres" else ""
        bounded_page = max(1, min(page, 1000))
        bounded_per_page = max(1, min(per_page, 25))

        cache_key = (
            media_type,
            category,
            clean_search.lower(),
            sort_by,
            bounded_page,
            bounded_per_page,
            clean_genre.lower(),
            season,
            season_year,
        )
        now = time.monotonic()
        cached = self._response_cache.get(cache_key)
        if cached is not None and (now - cached[0]) <= self.CACHE_TTL_SECONDS:
            self.last_active_sources = list(cached[3])
            return list(cached[1]), cached[2]

        source_fetchers = [
            ("AniList", self._fetch_anilist),
            ("Kitsu", self._fetch_kitsu),
            ("Shikimori", self._fetch_shikimori),
            ("MAL", self._fetch_jikan),
        ]

        # When testing/injecting a custom single endpoint (not AniList), query only AniList fetcher.
        if self.endpoint != ANILIST_GRAPHQL_URL:
            source_fetchers = [("AniList", self._fetch_anilist)]

        results_by_source: dict[str, tuple[list[CatalogItem], bool]] = {}
        errors: list[Exception] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(source_fetchers)) as pool:
            future_map = {
                pool.submit(
                    fn,
                    media_type=media_type,
                    category=category,
                    search_query=clean_search,
                    sort_by=sort_by,
                    page=bounded_page,
                    per_page=bounded_per_page,
                    genre=clean_genre,
                    season=season,
                    season_year=season_year,
                ): name
                for name, fn in source_fetchers
            }
            for future in concurrent.futures.as_completed(future_map):
                name = future_map[future]
                try:
                    results_by_source[name] = future.result()
                except Exception as exc:
                    errors.append(exc)

        if not results_by_source:
            for exc in errors:
                if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                    raise CatalogError(
                        "Catalog services are temporarily rate-limited. Please wait a moment and retry."
                    ) from exc
                if isinstance(exc, CatalogError):
                    raise exc
            raise CatalogError(
                "Could not reach any anime/manga catalog source. Check your internet connection and try again."
            )

        ordered_items: list[CatalogItem] = []
        active_sources: list[str] = []
        any_next = False
        for name, _fn in source_fetchers:
            if name in results_by_source:
                src_items, src_next = results_by_source[name]
                if src_items:
                    active_sources.append(name)
                ordered_items.extend(src_items)
                any_next = any_next or src_next

        self.last_active_sources = active_sources
        deduped = deduplicate_catalog_items(ordered_items)
        deduped = self._enrich_missing_metadata(deduped)
        if category == CatalogCategory.TOP_RANKED:
            deduped.sort(key=lambda item: (-(item.community_score or 0.0), item.title.lower()))
            start_rank = (bounded_page - 1) * len(deduped) + 1
            deduped = [replace(item, rank=start_rank + idx) for idx, item in enumerate(deduped)]

        if len(self._response_cache) >= self.MAX_CACHE_ENTRIES:
            oldest_key = next(iter(self._response_cache))
            self._response_cache.pop(oldest_key, None)
        self._response_cache[cache_key] = (now, list(deduped), any_next, list(active_sources))
        return deduped, any_next

    def _fetch_anilist_recommendations_for_seed(
        self,
        *,
        seed_title: str,
        media_type: MediaType,
    ) -> list[CatalogItem]:
        """Fetch AniList community recommendations for one seed anime or manga."""
        variables = {
            "search": seed_title[:MAX_SEARCH_LENGTH],
            "mediaType": "MANGA" if media_type == MediaType.MANGA else "ANIME",
        }
        payload = json.dumps({"query": _ANILIST_REC_QUERY, "variables": variables}).encode("utf-8")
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
        with _SAFE_OPENER.open(request, timeout=self.timeout) as response:
            raw_bytes = _read_bounded(response, MAX_JSON_BYTES)
            parsed = json.loads(raw_bytes.decode("utf-8"))

        media_node = (parsed.get("data") or {}).get("Media") or {}
        rec_nodes = ((media_node.get("recommendations") or {}).get("nodes") or [])
        results: list[CatalogItem] = []
        for node in rec_nodes:
            rec_media = (node or {}).get("mediaRecommendation")
            if not rec_media:
                continue
            parsed_item = parse_anilist_media(rec_media, media_type=media_type)
            results.append(
                replace(parsed_item, recommendation_reason=f"Because you liked {seed_title}")
            )
        return results

    def _fetch_anilist_by_genres(
        self,
        *,
        media_type: MediaType,
        genres: list[str],
        per_page: int = 10,
    ) -> list[CatalogItem]:
        """Fetch top-rated titles matching preferred genres (or overall top picks if empty)."""
        variables: dict[str, Any] = {
            "page": 1,
            "perPage": per_page,
            "mediaType": "MANGA" if media_type == MediaType.MANGA else "ANIME",
            "sort": ["SCORE_DESC", "POPULARITY_DESC"],
        }
        if genres:
            variables["genres"] = genres[:3]

        payload = json.dumps({"query": _ANILIST_QUERY, "variables": variables}).encode("utf-8")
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
        with _SAFE_OPENER.open(request, timeout=self.timeout) as response:
            raw_bytes = _read_bounded(response, MAX_JSON_BYTES)
            parsed = json.loads(raw_bytes.decode("utf-8"))

        media_list = ((parsed.get("data") or {}).get("Page") or {}).get("media") or []
        reason = (
            f"Matches your top genres: {', '.join(genres[:2])}"
            if genres
            else "Highly rated starter pick"
        )
        return [
            replace(parse_anilist_media(entry, media_type=media_type), recommendation_reason=reason)
            for entry in media_list
        ]

    def fetch_recommendations(
        self,
        *,
        seed_entries: list[tuple[MediaType, str]],
        top_genres: list[str],
        exclude_keys: set[tuple[MediaType, str]],
        target_media_type: Optional[MediaType] = None,
    ) -> tuple[list[CatalogItem], list[str]]:
        """Generate personalized Anime & Manga recommendations across multiple sources.

        Returns `(recommended_items, active_sources)`.
        """
        target_types = (
            [target_media_type]
            if target_media_type is not None
            else [MediaType.ANIME, MediaType.MANGA]
        )

        # Pick up to 3 seed titles matching requested target media types.
        filtered_seeds = [
            (mtype, title)
            for (mtype, title) in seed_entries
            if mtype in target_types and title.strip()
        ][:3]

        tasks: list[tuple[str, Any]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for mtype, seed_title in filtered_seeds:
                tasks.append((
                    "AniList",
                    pool.submit(
                        self._fetch_anilist_recommendations_for_seed,
                        seed_title=seed_title,
                        media_type=mtype,
                    ),
                ))

            for mtype in target_types:
                tasks.append((
                    "AniList",
                    pool.submit(
                        self._fetch_anilist_by_genres,
                        media_type=mtype,
                        genres=top_genres,
                        per_page=10,
                    ),
                ))
                # Pull top-rated Anime/Manga from Kitsu & Shikimori as well for multi-source breadth.
                tasks.append((
                    "Kitsu",
                    pool.submit(
                        lambda mt=mtype: [
                            replace(
                                item,
                                recommendation_reason=(
                                    f"Popular in {mt.value}"
                                    if not top_genres
                                    else f"Top-rated {mt.value} pick"
                                ),
                            )
                            for item in self._fetch_kitsu(
                                media_type=mt,
                                category=CatalogCategory.RELEASED,
                                search_query="",
                                sort_by=CatalogSort.TOP_RATED,
                                page=1,
                                per_page=6,
                            )[0]
                        ]
                    ),
                ))
                tasks.append((
                    "Shikimori",
                    pool.submit(
                        lambda mt=mtype: [
                            replace(
                                item,
                                recommendation_reason=f"Top-ranked {mt.value} pick",
                            )
                            for item in self._fetch_shikimori(
                                media_type=mt,
                                category=CatalogCategory.RELEASED,
                                search_query="",
                                sort_by=CatalogSort.TOP_RATED,
                                page=1,
                                per_page=6,
                            )[0]
                        ]
                    ),
                ))

            collected: list[CatalogItem] = []
            active_sources: list[str] = []
            success_count = 0
            for src_name, future in tasks:
                try:
                    batch = future.result()
                    success_count += 1
                    if batch and src_name not in active_sources:
                        active_sources.append(src_name)
                    collected.extend(batch)
                except Exception:
                    continue

        if success_count == 0:
            raise CatalogError(
                "Could not fetch recommendations right now. Check your internet connection and retry."
            )

        deduped = deduplicate_catalog_items(collected)
        deduped = self._enrich_missing_metadata(deduped)

        def _is_excluded(item: CatalogItem) -> bool:
            if item.unique_key in exclude_keys:
                return True
            for alias in (item.title, *item.aliases):
                norm = normalize_title_key(alias)
                if norm and (item.media_type, norm) in exclude_keys:
                    return True
            return False

        filtered = [
            item
            for item in deduped
            if not _is_excluded(item) and item.media_type in target_types
        ]
        # Rank personalized 'Because you liked...' picks first, then by community score.
        filtered.sort(
            key=lambda item: (
                0 if item.recommendation_reason.startswith("Because you liked") else 1,
                -(item.community_score or 0.0),
                item.title.lower(),
            )
        )
        return filtered[:24], active_sources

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
        slug = _SAFE_FILENAME_RE.sub("_", title.lower()).strip("_")[:40] or "entry"
        target_path = (covers_dir / f"{int(external_id)}_{slug}.jpg").resolve()
        if not target_path.is_relative_to(covers_dir.resolve()):
            return ""
        if target_path.is_symlink():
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
