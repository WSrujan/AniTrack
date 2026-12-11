"""Automated tests for AnimeService business logic, progress tracking, and statistics."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from anitrack.database import AnimeDatabase  # noqa: E402
from anitrack.models import AnimeStatus, MediaType, ValidationError  # noqa: E402
from anitrack.service import AnimeService  # noqa: E402


class TestAnimeService(unittest.TestCase):
    """Tests for validation, episode progress rules, ongoing anime, and summaries."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self._tmp_dir.name)
        self.db = AnimeDatabase(self.base_dir / "service_test.db")
        self.service = AnimeService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self._tmp_dir.cleanup()

    def test_input_validation_errors(self) -> None:
        with self.assertRaises(ValidationError):
            self.service.add_anime(title="   ")

        with self.assertRaises(ValidationError):
            self.service.add_anime(title="Bad Year", release_year=1850)

        with self.assertRaises(ValidationError):
            self.service.add_anime(title="Negative Watched", watched_episodes=-1)

        with self.assertRaises(ValidationError):
            self.service.add_anime(title="Zero Total", total_episodes=0)

        with self.assertRaises(ValidationError):
            self.service.add_anime(title="Over Watched", total_episodes=12, watched_episodes=13)

        with self.assertRaises(ValidationError):
            self.service.add_anime(title="Bad Rating", personal_rating=10.5)

        with self.assertRaises(ValidationError):
            self.service.add_anime(title="Bad Status", status="InvalidStatus")

    def test_auto_complete_when_all_episodes_watched_on_add_and_increment(self) -> None:
        # Directly adding 12/12 should auto-mark Completed even if Planned was passed
        direct = self.service.add_anime(
            title="Cyberpunk: Edgerunners",
            total_episodes=10,
            watched_episodes=10,
            status=AnimeStatus.WATCHING,
        )
        self.assertEqual(direct.status, AnimeStatus.COMPLETED)

        # Incrementing from Planned 0/12 -> 1/12 transitions to Watching, then 12/12 -> Completed
        show = self.service.add_anime(
            title="Odd Taxi",
            total_episodes=13,
            watched_episodes=0,
            status=AnimeStatus.PLANNED,
        )
        assert show.id is not None

        started = self.service.change_episode_progress(show.id, 1)
        self.assertEqual(started.watched_episodes, 1)
        self.assertEqual(started.status, AnimeStatus.WATCHING)

        near_end = self.service.change_episode_progress(show.id, 11)
        self.assertEqual(near_end.watched_episodes, 12)
        self.assertEqual(near_end.status, AnimeStatus.WATCHING)

        completed = self.service.change_episode_progress(show.id, 1)
        self.assertEqual(completed.watched_episodes, 13)
        self.assertEqual(completed.status, AnimeStatus.COMPLETED)
        self.assertEqual(completed.progress_percent, 100)

        # Incrementing past max clamps cleanly
        clamped = self.service.change_episode_progress(show.id, 5)
        self.assertEqual(clamped.watched_episodes, 13)

        # Decrementing below total from Completed reverts to Watching
        reverted = self.service.change_episode_progress(show.id, -1)
        self.assertEqual(reverted.watched_episodes, 12)
        self.assertEqual(reverted.status, AnimeStatus.WATCHING)

        # Decrementing below 0 clamps at 0
        zeroed = self.service.change_episode_progress(show.id, -99)
        self.assertEqual(zeroed.watched_episodes, 0)

    def test_ongoing_anime_unknown_total_episodes(self) -> None:
        ongoing = self.service.add_anime(
            title="One Piece",
            total_episodes=None,
            watched_episodes=1100,
            status=AnimeStatus.WATCHING,
        )
        assert ongoing.id is not None
        self.assertTrue(ongoing.is_ongoing)
        self.assertIsNone(ongoing.progress_ratio)
        self.assertIsNone(ongoing.progress_percent)
        self.assertEqual(ongoing.episodes_display, "1100 / ? eps")

        next_ep = self.service.change_episode_progress(ongoing.id, 1)
        self.assertEqual(next_ep.watched_episodes, 1101)
        self.assertEqual(next_ep.status, AnimeStatus.WATCHING)

    def test_toggle_favorite_and_dashboard_and_statistics(self) -> None:
        a1 = self.service.add_anime(
            title="Show A",
            genre="Action, Fantasy",
            total_episodes=12,
            watched_episodes=12,
            personal_rating=9.0,
            is_favorite=True,
        )
        a2 = self.service.add_anime(
            title="Show B",
            genre="Fantasy, Drama",
            total_episodes=None,
            watched_episodes=5,
            status=AnimeStatus.WATCHING,
            personal_rating=8.0,
            is_favorite=False,
        )
        self.service.add_anime(
            title="Show C",
            genre="Comedy",
            total_episodes=24,
            watched_episodes=0,
            status=AnimeStatus.PLANNED,
        )
        self.service.add_anime(
            title="Show D",
            genre="Action",
            total_episodes=12,
            watched_episodes=4,
            status=AnimeStatus.ON_HOLD,
        )
        self.service.add_anime(
            title="Show E",
            genre="Horror",
            total_episodes=12,
            watched_episodes=2,
            status=AnimeStatus.DROPPED,
        )

        assert a2.id is not None
        toggled = self.service.toggle_favorite(a2.id)
        self.assertTrue(toggled.is_favorite)

        dash = self.service.get_dashboard_summary(recent_limit=3)
        self.assertEqual(dash.total_anime, 5)
        self.assertEqual(dash.watching_count, 1)
        self.assertEqual(dash.completed_count, 1)
        self.assertEqual(dash.planned_count, 1)
        self.assertEqual(dash.on_hold_count, 1)
        self.assertEqual(dash.dropped_count, 1)
        self.assertEqual(dash.total_episodes_watched, 23)
        self.assertEqual(dash.favorites_count, 2)
        self.assertEqual(len(dash.recently_updated), 3)
        self.assertIsNotNone(a1.id)

        stats = self.service.get_statistics_summary()
        self.assertEqual(stats.total_anime, 5)
        self.assertEqual(stats.total_episodes_watched, 23)
        self.assertEqual(stats.average_rating, 8.5)
        self.assertEqual(stats.rated_count, 2)
        self.assertEqual(stats.ongoing_count, 1)
        self.assertEqual(stats.favorites_count, 2)
        # Action and Fantasy each appear twice
        top_two = dict(stats.favorite_genres[:2])
        self.assertEqual(top_two["Action"], 2)
        self.assertEqual(top_two["Fantasy"], 2)

    def test_manga_chapters_and_separate_totals_in_summaries(self) -> None:
        self.service.add_anime(
            title="Vinland Saga",
            media_type=MediaType.ANIME,
            total_episodes=24,
            watched_episodes=10,
            status=AnimeStatus.WATCHING,
        )
        manga = self.service.add_anime(
            title="Vinland Saga",
            media_type=MediaType.MANGA,
            total_episodes=220,
            watched_episodes=219,
            status=AnimeStatus.WATCHING,
        )
        assert manga.id is not None
        completed_manga = self.service.change_episode_progress(manga.id, 1)
        self.assertEqual(completed_manga.status, AnimeStatus.COMPLETED)
        self.assertEqual(completed_manga.episodes_display, "220 / 220 ch")

        dash = self.service.get_dashboard_summary()
        self.assertEqual(dash.anime_count, 1)
        self.assertEqual(dash.manga_count, 1)
        self.assertEqual(dash.total_episodes_watched, 10)
        self.assertEqual(dash.total_chapters_read, 220)

        stats = self.service.get_statistics_summary()
        self.assertEqual(stats.anime_count, 1)
        self.assertEqual(stats.manga_count, 1)
        self.assertEqual(stats.total_episodes_watched, 10)
        self.assertEqual(stats.total_chapters_read, 220)

    def test_recommendation_profile_prioritizes_favorites_and_excludes_dropped(self) -> None:
        self.service.add_anime(
            title="Frieren",
            media_type=MediaType.ANIME,
            genre="Adventure, Fantasy",
            status=AnimeStatus.COMPLETED,
            personal_rating=9.5,
            is_favorite=True,
        )
        self.service.add_anime(
            title="Berserk",
            media_type=MediaType.MANGA,
            genre="Action, Fantasy",
            status=AnimeStatus.WATCHING,
            personal_rating=9.0,
        )
        self.service.add_anime(
            title="Bad Show",
            media_type=MediaType.ANIME,
            genre="Horror",
            status=AnimeStatus.DROPPED,
            personal_rating=3.0,
        )
        seeds, top_genres, exclude_keys = self.service.get_recommendation_profile()
        self.assertEqual(seeds[0], (MediaType.ANIME, "Frieren"))
        self.assertIn((MediaType.MANGA, "Berserk"), seeds)
        self.assertNotIn((MediaType.ANIME, "Bad Show"), seeds)
        self.assertEqual(top_genres[0], "Fantasy")
        self.assertIn((MediaType.ANIME, "frieren"), exclude_keys)
        self.assertIn((MediaType.MANGA, "berserk"), exclude_keys)

    def test_rewatch_dates_and_score_distribution(self) -> None:
        entry = self.service.add_anime(
            title="Mob Psycho 100",
            total_episodes=12,
            watched_episodes=0,
            status=AnimeStatus.PLANNED,
            personal_rating=9.4,
        )
        assert entry.id is not None
        started = self.service.change_episode_progress(entry.id, 1)
        self.assertTrue(started.start_date)
        self.assertEqual(started.finish_date, "")

        completed = self.service.change_episode_progress(entry.id, 11)
        self.assertEqual(completed.status, AnimeStatus.COMPLETED)
        self.assertTrue(completed.finish_date)

        rewatched = self.service.increment_rewatch(entry.id, 2)
        self.assertEqual(rewatched.rewatch_count, 2)

        stats = self.service.get_statistics_summary()
        self.assertEqual(stats.total_rewatches, 2)
        dist = dict(stats.score_distribution)
        self.assertEqual(dist[9], 1)

        with self.assertRaises(ValidationError):
            self.service.add_anime(
                title="Invalid Dates",
                start_date="2026-05-10",
                finish_date="2026-05-01",
            )

    def test_dismiss_and_reset_recommendations(self) -> None:
        self.service.dismiss_recommendation(MediaType.ANIME, "Glasslip")
        self.service.dismiss_recommendation(MediaType.MANGA, "Rent-A-Girlfriend")
        self.assertEqual(self.service.count_dismissed_recommendations(), 2)

        _seeds, _genres, exclude_keys = self.service.get_recommendation_profile()
        self.assertIn((MediaType.ANIME, "glasslip"), exclude_keys)
        self.assertIn((MediaType.MANGA, "rent a girlfriend"), exclude_keys)

        cleared = self.service.clear_dismissed_recommendations()
        self.assertEqual(cleared, 2)
        self.assertEqual(self.service.count_dismissed_recommendations(), 0)

    def test_duplicate_add_rejected_and_watch_hours_computed(self) -> None:
        self.service.add_anime(
            title="Steins;Gate",
            media_type=MediaType.ANIME,
            total_episodes=24,
            watched_episodes=24,
        )
        with self.assertRaises(ValidationError):
            self.service.add_anime(title="steins gate", media_type=MediaType.ANIME)

        # Same title as Manga is allowed
        self.service.add_anime(title="Steins;Gate", media_type=MediaType.MANGA)

        stats = self.service.get_statistics_summary()
        self.assertEqual(stats.estimated_watch_hours, 9.6)
        self.assertEqual(stats.completion_rate, 50.0)


if __name__ == "__main__":
    unittest.main()
