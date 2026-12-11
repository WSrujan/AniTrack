"""Automated tests for the online catalog parser and client."""

from __future__ import annotations

import json
import sys
import urllib.error
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from anitrack.catalog import (  # noqa: E402
    AnimeCatalogClient,
    CatalogCategory,
    CatalogError,
    CatalogItem,
    CatalogSort,
    MAX_JSON_BYTES,
    clean_synopsis,
    deduplicate_catalog_items,
    is_safe_https_url,
    parse_anilist_media,
    parse_jikan_media,
    parse_kitsu_media,
    parse_shikimori_media,
)
from anitrack.models import MediaType  # noqa: E402


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._bytes = json.dumps(payload).encode("utf-8")

    def read(self, amt: int = -1) -> bytes:
        return self._bytes if amt < 0 else self._bytes[:amt]

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


class TestCatalogClient(unittest.TestCase):
    """Tests for AniList payload parsing, HTML cleanup, and error handling."""

    def test_clean_synopsis_strips_html_and_truncates(self) -> None:
        raw = "<p>A <i>story</i> about &amp; friends.<br><br>Adventures await.</p>"
        cleaned = clean_synopsis(raw, max_length=100)
        self.assertEqual(cleaned, "A story about & friends. Adventures await.")

        short = clean_synopsis("A" * 50, max_length=20)
        self.assertEqual(len(short), 20)
        self.assertTrue(short.endswith("..."))

    def test_parse_anilist_media_airing_and_released(self) -> None:
        airing_raw = {
            "id": 21,
            "title": {"english": None, "romaji": "ONE PIECE"},
            "episodes": None,
            "seasonYear": None,
            "startDate": {"year": 1999},
            "averageScore": 87,
            "genres": ["Action", "Adventure"],
            "status": "RELEASING",
            "description": "Pirates search for treasure.",
            "coverImage": {"large": "https://example.com/onepiece.jpg"},
        }
        airing = parse_anilist_media(airing_raw)
        self.assertEqual(airing.title, "ONE PIECE")
        self.assertEqual(airing.release_status, "Currently Airing")
        self.assertIsNone(airing.total_episodes)
        self.assertEqual(airing.episodes_label, "Ongoing (? eps)")
        self.assertEqual(airing.release_year, 1999)
        self.assertEqual(airing.community_score, 8.7)

        released_raw = {
            "id": 154587,
            "title": {"english": "Frieren: Beyond Journey's End", "romaji": "Sousou no Frieren"},
            "episodes": 28,
            "seasonYear": 2023,
            "averageScore": 91,
            "genres": ["Adventure", "Drama", "Fantasy"],
            "status": "FINISHED",
            "description": "An elf mage reflects on mortality.",
            "coverImage": {"large": "https://example.com/frieren.jpg"},
        }
        released = parse_anilist_media(released_raw)
        self.assertEqual(released.title, "Frieren: Beyond Journey's End")
        self.assertEqual(released.release_status, "Released")
        self.assertEqual(released.total_episodes, 28)
        self.assertEqual(released.episodes_label, "28 eps")
        self.assertEqual(released.community_score, 9.1)

        manga_raw = {
            "id": 30002,
            "title": {"english": "Berserk", "romaji": "Berserk"},
            "episodes": None,
            "chapters": 376,
            "seasonYear": None,
            "startDate": {"year": 1989},
            "averageScore": 93,
            "genres": ["Action", "Dark Fantasy"],
            "status": "RELEASING",
            "description": "Guts battles fate.",
            "coverImage": {"large": "https://s4.anilist.co/berserk.jpg"},
        }
        manga = parse_anilist_media(manga_raw, media_type=MediaType.MANGA)
        self.assertEqual(manga.media_type, MediaType.MANGA)
        self.assertEqual(manga.release_status, "Publishing")
        self.assertEqual(manga.total_episodes, 376)
        self.assertEqual(manga.episodes_label, "376 ch")

    def test_fetch_anime_parses_response_and_handles_network_errors(self) -> None:
        client = AnimeCatalogClient()
        fake_payload = {
            "data": {
                "Page": {
                    "pageInfo": {"currentPage": 1, "hasNextPage": True},
                    "media": [
                        {
                            "id": 100,
                            "title": {"english": "Test Show", "romaji": "Test Show"},
                            "episodes": 12,
                            "seasonYear": 2026,
                            "averageScore": 82,
                            "genres": ["Action"],
                            "status": "RELEASING",
                            "description": "Test description.",
                            "coverImage": {"large": ""},
                        }
                    ],
                }
            }
        }

        with patch("anitrack.catalog._SAFE_OPENER.open", return_value=_FakeHTTPResponse(fake_payload)):
            items, has_next = client.fetch_anime(
                category=CatalogCategory.AIRING,
                search_query="Test",
                sort_by=CatalogSort.TRENDING,
                page=1,
            )

        self.assertTrue(has_next)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "Test Show")
        self.assertEqual(items[0].release_status, "Currently Airing")

        with patch("anitrack.catalog._SAFE_OPENER.open", side_effect=urllib.error.URLError("offline")):
            with self.assertRaises(CatalogError):
                client.fetch_anime(category=CatalogCategory.RELEASED)

        http_429 = urllib.error.HTTPError(
            url="https://graphql.anilist.co",
            code=429,
            msg="Too Many Requests",
            hdrs=None,
            fp=BytesIO(b""),
        )
        with patch("anitrack.catalog._SAFE_OPENER.open", side_effect=http_429):
            with self.assertRaises(CatalogError) as ctx:
                client.fetch_anime(category=CatalogCategory.RELEASED)
            self.assertIn("rate-limited", str(ctx.exception).lower())

    def test_security_url_validation_and_size_bounds(self) -> None:
        self.assertTrue(is_safe_https_url("https://s4.anilist.co/cover.jpg"))
        for unsafe in (
            "",
            "http://s4.anilist.co/cover.jpg",
            "file:///C:/Windows/win.ini",
            "ftp://example.com/file.jpg",
            "https://localhost/api",
            "https://127.0.0.1/api",
            "https://169.254.169.254/latest/meta-data",
            "https://192.168.1.10/cover.jpg",
            "https://user:secret@example.com/cover.jpg",
        ):
            self.assertFalse(is_safe_https_url(unsafe), f"Expected unsafe URL rejected: {unsafe}")

        with self.assertRaises(ValueError):
            AnimeCatalogClient(endpoint="http://graphql.anilist.co")

        parsed = parse_anilist_media(
            {
                "id": 999,
                "title": {"english": "Unsafe Cover"},
                "coverImage": {"large": "file:///etc/passwd"},
            }
        )
        self.assertEqual(parsed.cover_url, "")

        # Oversized API payload must be rejected
        oversized_resp = BytesIO(b"x" * (MAX_JSON_BYTES + 10))
        oversized_resp.__enter__ = lambda: oversized_resp  # type: ignore[method-assign]
        oversized_resp.__exit__ = lambda *_a: None  # type: ignore[method-assign]
        client = AnimeCatalogClient()
        with patch("anitrack.catalog._SAFE_OPENER.open", return_value=oversized_resp):
            with self.assertRaises(CatalogError):
                client.fetch_anime(category=CatalogCategory.AIRING)

        self.assertFalse(is_safe_https_url("https://secret.internal/data"))
        self.assertFalse(is_safe_https_url("https://nas.local/cover.jpg"))

    def test_multi_source_parsers_and_deduplication(self) -> None:
        anilist_item = CatalogItem(
            external_id=21,
            title="ONE PIECE",
            genres=["Action", "Adventure"],
            release_year=1999,
            total_episodes=None,
            release_status="Currently Airing",
            community_score=8.7,
            cover_url="https://s4.anilist.co/onepiece.jpg",
            synopsis="",
            media_type=MediaType.ANIME,
            sources=("AniList",),
            mal_id=21,
        )
        kitsu_item = parse_kitsu_media(
            {
                "id": "12",
                "attributes": {
                    "canonicalTitle": "One Piece",
                    "titles": {"en": "One Piece"},
                    "episodeCount": None,
                    "averageRating": "84.0",
                    "startDate": "1999-10-20",
                    "status": "current",
                    "synopsis": "Gol D. Roger treasure hunt.",
                    "posterImage": {"medium": "https://media.kitsu.app/onepiece.jpg"},
                },
                "relationships": {"genres": {"data": [{"id": "1"}]}},
            },
            genres_by_id={"1": "Fantasy"},
            media_type=MediaType.ANIME,
        )
        shikimori_item = parse_shikimori_media(
            {
                "id": "21",
                "name": "One Piece!",
                "english": "One Piece",
                "status": "ongoing",
                "episodes": 0,
                "score": 8.72,
                "airedOn": {"year": 1999},
                "kind": "tv",
                "genres": [{"name": "Action"}],
                "studios": [{"name": "Toei Animation"}],
                "poster": {"mainUrl": "https://shikimori.io/uploads/poster/animes/21/main.webp"},
            },
            media_type=MediaType.ANIME,
        )
        jikan_item = parse_jikan_media(
            {
                "mal_id": 21,
                "title": "One Piece",
                "status": "Currently Airing",
                "episodes": None,
                "year": 1999,
                "score": 8.72,
                "genres": [{"name": "Action"}],
                "synopsis": "MAL synopsis.",
                "images": {"jpg": {"large_image_url": "https://cdn.myanimelist.net/onepiece.jpg"}},
            },
            media_type=MediaType.ANIME,
        )

        deduped = deduplicate_catalog_items([anilist_item, kitsu_item, shikimori_item, jikan_item])
        self.assertEqual(len(deduped), 1)
        merged = deduped[0]
        self.assertEqual(merged.sources, ("AniList", "Kitsu", "Shikimori", "MAL"))
        # Synopsis was filled from Kitsu because AniList had empty synopsis
        self.assertEqual(merged.synopsis, "Gol D. Roger treasure hunt.")
        self.assertEqual(merged.cover_url, "https://s4.anilist.co/onepiece.jpg")

        # Verify Romaji vs English alias deduplication without MAL ID
        en_only = parse_anilist_media(
            {
                "id": 195516,
                "title": {"english": "The Apothecary Diaries Season 3", "romaji": "Kusuriya no Hitorigoto 3rd Season"},
                "description": "Maomao returns.",
                "status": "RELEASING",
            }
        )
        romaji_only = parse_shikimori_media(
            {
                "id": "59999",
                "name": "Kusuriya no Hitorigoto 3rd Season",
                "english": "",
                "status": "ongoing",
            }
        )
        alias_merged = deduplicate_catalog_items([en_only, romaji_only])
        self.assertEqual(len(alias_merged), 1)
        self.assertEqual(alias_merged[0].sources, ("AniList", "Shikimori"))
        self.assertEqual(alias_merged[0].synopsis, "Maomao returns.")

    def test_multi_source_fetch_tolerates_partial_source_failure(self) -> None:
        client = AnimeCatalogClient()
        sample_a = CatalogItem(
            external_id=1,
            title="Show Alpha",
            genres=["Action"],
            release_year=2025,
            total_episodes=12,
            release_status="Released",
            community_score=8.1,
            cover_url="",
            synopsis="Alpha",
            sources=("AniList",),
        )
        sample_b = CatalogItem(
            external_id=2,
            title="Show Alpha",
            genres=["Action"],
            release_year=2025,
            total_episodes=12,
            release_status="Released",
            community_score=8.2,
            cover_url="",
            synopsis="Alpha from Kitsu",
            sources=("Kitsu",),
        )
        sample_c = CatalogItem(
            external_id=3,
            title="Show Beta",
            genres=["Drama"],
            release_year=2026,
            total_episodes=None,
            release_status="Currently Airing",
            community_score=8.5,
            cover_url="",
            synopsis="Beta",
            sources=("Shikimori",),
        )

        with (
            patch.object(client, "_fetch_anilist", return_value=([sample_a], True)),
            patch.object(client, "_fetch_kitsu", return_value=([sample_b], False)),
            patch.object(client, "_fetch_shikimori", return_value=([sample_c], False)),
            patch.object(client, "_fetch_jikan", side_effect=TimeoutError("timed out")),
        ):
            items, has_next = client.fetch_anime(category=CatalogCategory.AIRING)

        self.assertTrue(has_next)
        self.assertEqual([i.title for i in items], ["Show Alpha", "Show Beta"])
        self.assertEqual(items[0].sources, ("AniList", "Kitsu"))
        self.assertEqual(client.last_active_sources, ["AniList", "Kitsu", "Shikimori"])

    def test_fetch_recommendations_excludes_library_and_merges_sources(self) -> None:
        client = AnimeCatalogClient()
        seed_rec = CatalogItem(
            external_id=21827,
            title="Violet Evergarden",
            genres=["Drama", "Fantasy"],
            release_year=2018,
            total_episodes=13,
            release_status="Released",
            community_score=8.5,
            cover_url="",
            synopsis="Emotional letters.",
            media_type=MediaType.ANIME,
            recommendation_reason="Because you liked Frieren",
        )
        already_in_lib = CatalogItem(
            external_id=154587,
            title="Frieren",
            genres=["Fantasy"],
            release_year=2023,
            total_episodes=28,
            release_status="Released",
            community_score=9.1,
            cover_url="",
            synopsis="Already watched.",
            media_type=MediaType.ANIME,
            mal_id=52991,
            aliases=("Frieren", "Sousou no Frieren"),
            recommendation_reason="Top pick",
        )
        dismissed_item = CatalogItem(
            external_id=99999,
            title="Dismissed Show",
            genres=["Action"],
            release_year=2024,
            total_episodes=12,
            release_status="Released",
            community_score=7.0,
            cover_url="",
            synopsis="Not interested.",
            media_type=MediaType.ANIME,
            mal_id=99999,
        )
        manga_rec = CatalogItem(
            external_id=30002,
            title="Vagabond",
            genres=["Action", "Drama"],
            release_year=1998,
            total_episodes=327,
            release_status="Released",
            community_score=9.2,
            cover_url="",
            synopsis="Samurai journey.",
            media_type=MediaType.MANGA,
            sources=("Kitsu",),
        )

        with (
            patch.object(client, "_fetch_anilist_recommendations_for_seed", return_value=[seed_rec]),
            patch.object(client, "_fetch_anilist_by_genres", return_value=[already_in_lib, dismissed_item]),
            patch.object(client, "_fetch_kitsu", return_value=([manga_rec], False)),
            patch.object(client, "_fetch_shikimori", return_value=([], False)),
        ):
            recs, sources = client.fetch_recommendations(
                seed_entries=[(MediaType.ANIME, "Frieren")],
                top_genres=["Fantasy"],
                exclude_keys={(MediaType.ANIME, "frieren"), (MediaType.ANIME, "dismissed show")},
                target_media_type=None,
            )

        titles = [item.title for item in recs]
        self.assertIn("Violet Evergarden", titles)
        self.assertIn("Vagabond", titles)
        self.assertNotIn("Frieren", titles)
        self.assertNotIn("Dismissed Show", titles)
        self.assertEqual(recs[0].title, "Violet Evergarden")
        self.assertIn("AniList", sources)

    def test_airing_countdown_label_formatting(self) -> None:
        import time

        item = parse_anilist_media(
            {
                "id": 195516,
                "title": {"english": "Apothecary Diaries S3"},
                "status": "RELEASING",
                "nextAiringEpisode": {
                    "episode": 12,
                    "airingAt": int(time.time()) + (2 * 86400 + 5 * 3600 + 120),
                },
            }
        )
        self.assertEqual(item.next_airing_episode, 12)
        self.assertTrue(item.airing_countdown_label.startswith("Ep 12 in 2d "))

    def test_ttl_cache_and_top_ranked_numbering(self) -> None:
        client = AnimeCatalogClient()
        item_low = CatalogItem(
            external_id=10,
            title="Lower Rated",
            genres=["Action"],
            release_year=2024,
            total_episodes=12,
            release_status="Released",
            community_score=7.5,
            cover_url="",
            synopsis="Low",
            mal_id=10,
        )
        item_high = CatalogItem(
            external_id=20,
            title="Higher Rated",
            genres=["Drama"],
            release_year=2025,
            total_episodes=24,
            release_status="Released",
            community_score=9.3,
            cover_url="",
            synopsis="High",
            mal_id=20,
        )

        with (
            patch.object(client, "_fetch_anilist", return_value=([item_low, item_high], True)) as ani_mock,
            patch.object(client, "_fetch_kitsu", return_value=([], False)),
            patch.object(client, "_fetch_shikimori", return_value=([], False)),
            patch.object(client, "_fetch_jikan", return_value=([], False)),
        ):
            first, has_next = client.fetch_anime(category=CatalogCategory.TOP_RANKED, page=1)
            second, _ = client.fetch_anime(category=CatalogCategory.TOP_RANKED, page=1)

        self.assertTrue(has_next)
        self.assertEqual(ani_mock.call_count, 1)  # Second call served from TTL cache
        self.assertEqual([i.title for i in first], ["Higher Rated", "Lower Rated"])
        self.assertEqual([i.rank for i in first], [1, 2])
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
