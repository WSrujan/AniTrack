"""Automated tests for SQLite persistence and parameterized queries."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from anitrack.database import AnimeDatabase  # noqa: E402
from anitrack.models import Anime, AnimeStatus, MediaType, SortOption  # noqa: E402


class TestAnimeDatabase(unittest.TestCase):
    """Tests for AnimeDatabase CRUD, filtering, sorting, and query safety."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp_dir.name) / "test_anitrack.db"
        self.db = AnimeDatabase(self.db_path)
        self.db.initialize()

    def tearDown(self) -> None:
        self.db.close()
        self._tmp_dir.cleanup()

    def test_insert_and_get_anime_roundtrip(self) -> None:
        entry = Anime(
            title="Frieren: Beyond Journey's End",
            genre="Adventure, Drama, Fantasy",
            release_year=2023,
            total_episodes=28,
            watched_episodes=28,
            status=AnimeStatus.COMPLETED,
            personal_rating=9.6,
            cover_image="covers/frieren.png",
            notes="Masterpiece fantasy.",
            is_favorite=True,
        )
        saved = self.db.insert_anime(entry)
        self.assertIsNotNone(saved.id)
        self.assertEqual(saved.title, "Frieren: Beyond Journey's End")
        self.assertEqual(saved.status, AnimeStatus.COMPLETED)
        self.assertEqual(saved.personal_rating, 9.6)
        self.assertTrue(saved.is_favorite)
        self.assertTrue(saved.created_at)
        self.assertTrue(saved.updated_at)

        fetched = self.db.get_anime(int(saved.id))
        self.assertEqual(fetched, saved)

    def test_insert_ongoing_anime_with_null_total_episodes_and_rating(self) -> None:
        saved = self.db.insert_anime(
            Anime(
                title="One Piece",
                genre="Action, Adventure",
                release_year=1999,
                total_episodes=None,
                watched_episodes=1100,
                status=AnimeStatus.WATCHING,
                personal_rating=None,
            )
        )
        self.assertIsNone(saved.total_episodes)
        self.assertIsNone(saved.personal_rating)
        self.assertTrue(saved.is_ongoing)

    def test_update_and_delete_anime(self) -> None:
        saved = self.db.insert_anime(Anime(title="Mob Psycho 100", total_episodes=12))
        assert saved.id is not None

        saved.watched_episodes = 6
        saved.status = AnimeStatus.WATCHING
        saved.is_favorite = True
        updated = self.db.update_anime(saved)

        self.assertEqual(updated.watched_episodes, 6)
        self.assertEqual(updated.status, AnimeStatus.WATCHING)
        self.assertTrue(updated.is_favorite)

        self.assertTrue(self.db.delete_anime(saved.id))
        self.assertFalse(self.db.delete_anime(saved.id))
        self.assertIsNone(self.db.get_anime(saved.id))

    def test_update_missing_or_unsaved_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.db.update_anime(Anime(title="Unsaved"))

        with self.assertRaises(LookupError):
            self.db.update_anime(Anime(id=99999, title="Missing"))

    def test_parameterized_queries_resist_sql_injection_and_escape_like(self) -> None:
        malicious = "Naruto'); DROP TABLE anime; --"
        saved = self.db.insert_anime(Anime(title=malicious, genre="Action"))
        self.db.insert_anime(Anime(title="100% Pure Anime", genre="Slice of Life"))
        self.assertEqual(self.db.count_anime(), 2)
        results = self.db.list_anime(search_query="DROP TABLE")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].id, saved.id)

        # Literal '%' in search query should not match every row
        pct_results = self.db.list_anime(search_query="%")
        self.assertEqual([a.title for a in pct_results], ["100% Pure Anime"])

    def test_atomic_attach_cover_only_when_empty(self) -> None:
        saved = self.db.insert_anime(Anime(title="Test Cover", cover_image=""))
        assert saved.id is not None
        self.assertTrue(self.db.update_cover_image_if_empty(saved.id, "covers/a.jpg"))
        self.assertFalse(self.db.update_cover_image_if_empty(saved.id, "covers/b.jpg"))
        reloaded = self.db.get_anime(saved.id)
        assert reloaded is not None
        self.assertEqual(reloaded.cover_image, "covers/a.jpg")

    def test_manga_persistence_filter_and_legacy_db_migration(self) -> None:
        manga = self.db.insert_anime(
            Anime(
                title="Berserk",
                media_type=MediaType.MANGA,
                genre="Action, Dark Fantasy",
                total_episodes=None,
                watched_episodes=376,
                status=AnimeStatus.WATCHING,
            )
        )
        self.db.insert_anime(
            Anime(
                title="Berserk",
                media_type=MediaType.ANIME,
                total_episodes=25,
                watched_episodes=25,
                status=AnimeStatus.COMPLETED,
            )
        )
        self.assertEqual(manga.media_type, MediaType.MANGA)
        self.assertEqual(manga.episodes_display, "376 / ? ch")
        only_manga = self.db.list_anime(media_type=MediaType.MANGA)
        self.assertEqual(len(only_manga), 1)
        self.assertEqual(only_manga[0].media_type, MediaType.MANGA)

        # Verify legacy DB without media_type column migrates cleanly
        import sqlite3

        legacy_path = Path(self._tmp_dir.name) / "legacy.db"
        conn = sqlite3.connect(legacy_path)
        conn.execute(
            """
            CREATE TABLE anime (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                genre TEXT NOT NULL DEFAULT '',
                release_year INTEGER,
                total_episodes INTEGER,
                watched_episodes INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'Planned',
                personal_rating REAL,
                cover_image TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                is_favorite INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO anime (title, created_at, updated_at) VALUES ('Old Anime', '2026-01-01', '2026-01-01');"
        )
        conn.commit()
        conn.close()

        migrated_db = AnimeDatabase(legacy_path)
        migrated_db.initialize()
        entries = migrated_db.list_anime()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].media_type, MediaType.ANIME)
        migrated_db.close()

    def test_filtering_and_sorting_modes(self) -> None:
        self.db.insert_anime(
            Anime(
                title="Zeta Gundam",
                genre="Mecha, Sci-Fi",
                release_year=1985,
                total_episodes=50,
                watched_episodes=25,
                status=AnimeStatus.WATCHING,
                personal_rating=8.4,
                is_favorite=False,
            )
        )
        self.db.insert_anime(
            Anime(
                title="Attack on Titan",
                genre="Action, Drama",
                release_year=2013,
                total_episodes=25,
                watched_episodes=25,
                status=AnimeStatus.COMPLETED,
                personal_rating=9.2,
                is_favorite=True,
                notes="Colossal titan reveal",
            )
        )
        self.db.insert_anime(
            Anime(
                title="Bleach",
                genre="Action, Supernatural",
                release_year=2004,
                total_episodes=None,
                watched_episodes=50,
                status=AnimeStatus.ON_HOLD,
                personal_rating=None,
                is_favorite=False,
            )
        )

        # Search across notes
        notes_match = self.db.list_anime(search_query="colossal")
        self.assertEqual([a.title for a in notes_match], ["Attack on Titan"])

        # Filter by genre + favorites
        fav_action = self.db.list_anime(genre="Action", favorites_only=True)
        self.assertEqual([a.title for a in fav_action], ["Attack on Titan"])

        # Sort by title A-Z
        by_title = self.db.list_anime(sort_by=SortOption.TITLE_ASC)
        self.assertEqual([a.title for a in by_title], ["Attack on Titan", "Bleach", "Zeta Gundam"])

        # Sort by rating (unrated last)
        by_rating = self.db.list_anime(sort_by=SortOption.RATING_DESC)
        self.assertEqual([a.title for a in by_rating], ["Attack on Titan", "Zeta Gundam", "Bleach"])

        # Sort by progress percentage (ongoing -1.0 last)
        by_progress = self.db.list_anime(sort_by=SortOption.PROGRESS_DESC)
        self.assertEqual([a.title for a in by_progress], ["Attack on Titan", "Zeta Gundam", "Bleach"])

        # Sort by release year newest
        by_year = self.db.list_anime(sort_by=SortOption.YEAR_DESC)
        self.assertEqual([a.title for a in by_year], ["Attack on Titan", "Bleach", "Zeta Gundam"])


if __name__ == "__main__":
    unittest.main()
