"""Application business logic for AniTrack."""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Optional

from anitrack.catalog import normalize_title_key
from anitrack.database import AnimeDatabase
from anitrack.models import (
    MAX_EPISODES,
    Anime,
    AnimeStatus,
    DashboardSummary,
    MediaType,
    SortOption,
    StatisticsSummary,
    ValidationError,
    validate_anime_data,
)


class AnimeService:
    """Coordinates validation, episode progress rules, library queries, and analytics."""

    def __init__(self, database: AnimeDatabase) -> None:
        self.db = database
        self.db.initialize()

    @staticmethod
    def _apply_progress_rules(anime: Anime, *, previous_watched: Optional[int] = None) -> Anime:
        """Apply automatic status transitions based on episode progress.

        - If total episodes are known and all episodes have been watched, mark as Completed.
        - If an entry was Planned and the user starts watching episodes (without completing it),
          automatically transition to Watching.
        - If an ongoing anime has an unknown total episode count, never auto-complete it.
        """
        if anime.total_episodes is not None and anime.total_episodes > 0:
            if anime.watched_episodes >= anime.total_episodes:
                anime.watched_episodes = anime.total_episodes
                anime.status = AnimeStatus.COMPLETED
                if not anime.finish_date:
                    anime.finish_date = date.today().isoformat()
            elif (
                previous_watched is not None
                and previous_watched >= anime.total_episodes
                and anime.status == AnimeStatus.COMPLETED
                and anime.watched_episodes < anime.total_episodes
            ):
                anime.status = AnimeStatus.WATCHING
            elif anime.status == AnimeStatus.PLANNED and anime.watched_episodes > 0:
                anime.status = AnimeStatus.WATCHING
        else:
            # Ongoing anime (total_episodes is None): cannot auto-complete by episode count.
            if anime.status == AnimeStatus.PLANNED and anime.watched_episodes > 0:
                anime.status = AnimeStatus.WATCHING

        if anime.watched_episodes > 0 and not anime.start_date and anime.status != AnimeStatus.PLANNED:
            anime.start_date = date.today().isoformat()
        return anime

    def add_anime(
        self,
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
        """Validate input, enforce progress rules, and persist a new anime or manga."""
        anime = validate_anime_data(
            title=title,
            media_type=media_type,
            genre=genre,
            release_year=release_year,
            total_episodes=total_episodes,
            watched_episodes=watched_episodes,
            status=status,
            personal_rating=personal_rating,
            cover_image=cover_image,
            notes=notes,
            is_favorite=is_favorite,
            rewatch_count=rewatch_count,
            start_date=start_date,
            finish_date=finish_date,
        )
        new_key = normalize_title_key(anime.title)
        for existing in self.db.list_anime(media_type=anime.media_type):
            if normalize_title_key(existing.title) == new_key:
                raise ValidationError(
                    f"'{anime.title}' ({anime.media_type.value}) is already in your library."
                )
        self._apply_progress_rules(anime)
        return self.db.insert_anime(anime)

    def update_anime(
        self,
        anime_id: int,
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
        """Validate input, enforce progress rules, and update an existing anime or manga."""
        existing = self.db.get_anime(anime_id)
        if existing is None:
            raise LookupError(f"Anime with id={anime_id} was not found.")

        updated = validate_anime_data(
            title=title,
            media_type=media_type,
            genre=genre,
            release_year=release_year,
            total_episodes=total_episodes,
            watched_episodes=watched_episodes,
            status=status,
            personal_rating=personal_rating,
            cover_image=cover_image,
            notes=notes,
            is_favorite=is_favorite,
            rewatch_count=rewatch_count,
            start_date=start_date,
            finish_date=finish_date,
        )
        updated.id = existing.id
        updated.created_at = existing.created_at
        self._apply_progress_rules(updated, previous_watched=existing.watched_episodes)
        return self.db.update_anime(updated)

    def delete_anime(self, anime_id: int) -> bool:
        """Remove an anime record by ID."""
        return self.db.delete_anime(anime_id)

    def get_anime(self, anime_id: int) -> Optional[Anime]:
        """Fetch an anime record by ID."""
        return self.db.get_anime(anime_id)

    def list_anime(
        self,
        *,
        search_query: str = "",
        media_type: Optional[MediaType] = None,
        status: Optional[AnimeStatus] = None,
        genre: str = "",
        favorites_only: bool = False,
        sort_by: SortOption = SortOption.RECENTLY_UPDATED,
    ) -> list[Anime]:
        """Return filtered and sorted anime/manga entries."""
        return self.db.list_anime(
            search_query=search_query,
            media_type=media_type,
            status=status,
            genre=genre,
            favorites_only=favorites_only,
            sort_by=sort_by,
        )

    def change_episode_progress(self, anime_id: int, delta: int) -> Anime:
        """Increase or decrease watched episodes by `delta` and update status automatically."""
        anime = self.db.get_anime(anime_id)
        if anime is None:
            raise LookupError(f"Anime with id={anime_id} was not found.")

        previous_watched = anime.watched_episodes
        new_watched = max(0, previous_watched + delta)
        if anime.total_episodes is not None:
            new_watched = min(new_watched, anime.total_episodes)
        else:
            new_watched = min(new_watched, MAX_EPISODES)

        anime.watched_episodes = new_watched
        self._apply_progress_rules(anime, previous_watched=previous_watched)
        return self.db.update_anime(anime)

    def toggle_favorite(self, anime_id: int) -> Anime:
        """Toggle an anime's favorite flag and persist the update."""
        anime = self.db.get_anime(anime_id)
        if anime is None:
            raise LookupError(f"Anime with id={anime_id} was not found.")
        anime.is_favorite = not anime.is_favorite
        return self.db.update_anime(anime)

    def increment_rewatch(self, anime_id: int, delta: int = 1) -> Anime:
        """Adjust an entry's rewatch/reread counter cleanly."""
        anime = self.db.get_anime(anime_id)
        if anime is None:
            raise LookupError(f"Anime with id={anime_id} was not found.")
        anime.rewatch_count = max(0, min(999, anime.rewatch_count + delta))
        return self.db.update_anime(anime)

    def import_entries(self, entries: list[Anime]) -> tuple[int, int]:
        """Bulk-import validated entries, skipping titles already present in the library.

        Returns `(imported_count, skipped_count)`.
        """
        existing = self.db.list_anime()
        existing_keys = {
            (item.media_type, normalize_title_key(item.title))
            for item in existing
            if normalize_title_key(item.title)
        }
        to_insert: list[Anime] = []
        skipped = 0

        for entry in entries:
            key = (entry.media_type, normalize_title_key(entry.title))
            if not key[1] or key in existing_keys:
                skipped += 1
                continue
            existing_keys.add(key)
            self._apply_progress_rules(entry)
            to_insert.append(entry)

        imported = self.db.insert_many(to_insert)
        return imported, skipped

    def attach_cover_image(self, anime_id: int, cover_image: str) -> bool:
        """Attach a cached cover image path to an entry if it currently has none."""
        clean_path = cover_image.strip()
        if not clean_path or "\x00" in clean_path:
            return False
        return self.db.update_cover_image_if_empty(anime_id, clean_path)

    def get_all_genres(self) -> list[str]:
        """Return a sorted list of distinct genres present across the library."""
        raw_genres = self.db.list_raw_genres()
        genre_map: dict[str, str] = {}
        for raw in raw_genres:
            for genre in raw.split(","):
                clean = genre.strip()
                if clean:
                    genre_map.setdefault(clean.lower(), clean)
        return sorted(genre_map.values(), key=str.lower)

    def get_dashboard_summary(self, recent_limit: int = 6) -> DashboardSummary:
        """Compute counts and recently updated entries for the Dashboard view."""
        entries = self.db.list_anime(sort_by=SortOption.RECENTLY_UPDATED)
        counts = Counter(entry.status for entry in entries)
        anime_count = sum(1 for entry in entries if entry.media_type == MediaType.ANIME)
        manga_count = sum(1 for entry in entries if entry.media_type == MediaType.MANGA)
        total_episodes = sum(
            entry.watched_episodes for entry in entries if entry.media_type == MediaType.ANIME
        )
        total_chapters = sum(
            entry.watched_episodes for entry in entries if entry.media_type == MediaType.MANGA
        )
        favorites_count = sum(1 for entry in entries if entry.is_favorite)

        return DashboardSummary(
            total_anime=len(entries),
            anime_count=anime_count,
            manga_count=manga_count,
            watching_count=counts[AnimeStatus.WATCHING],
            completed_count=counts[AnimeStatus.COMPLETED],
            planned_count=counts[AnimeStatus.PLANNED],
            on_hold_count=counts[AnimeStatus.ON_HOLD],
            dropped_count=counts[AnimeStatus.DROPPED],
            total_episodes_watched=total_episodes,
            total_chapters_read=total_chapters,
            favorites_count=favorites_count,
            recently_updated=entries[:recent_limit],
        )

    def get_statistics_summary(self, top_genres_limit: int = 8) -> StatisticsSummary:
        """Compute aggregate statistics for the Statistics view."""
        entries = self.db.list_anime()
        total_anime = len(entries)
        anime_count = sum(1 for entry in entries if entry.media_type == MediaType.ANIME)
        manga_count = sum(1 for entry in entries if entry.media_type == MediaType.MANGA)
        total_episodes = sum(
            entry.watched_episodes for entry in entries if entry.media_type == MediaType.ANIME
        )
        total_chapters = sum(
            entry.watched_episodes for entry in entries if entry.media_type == MediaType.MANGA
        )

        ratings = [entry.personal_rating for entry in entries if entry.personal_rating is not None]
        avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None
        total_rewatches = sum(entry.rewatch_count for entry in entries)

        score_buckets: Counter[int] = Counter()
        for r in ratings:
            bucket = max(1, min(10, round(r)))
            score_buckets[bucket] += 1
        score_distribution = [(score, score_buckets[score]) for score in range(10, 0, -1)]

        favorites_count = sum(1 for entry in entries if entry.is_favorite)
        ongoing_count = sum(1 for entry in entries if entry.is_ongoing)

        genre_counter: Counter[str] = Counter()
        genre_display_names: dict[str, str] = {}
        for entry in entries:
            for genre in entry.genres_list:
                key = genre.lower()
                genre_display_names.setdefault(key, genre)
                genre_counter[key] += 1

        favorite_genres = [
            (genre_display_names[key], count)
            for key, count in sorted(genre_counter.items(), key=lambda item: (-item[1], item[0]))
        ][:top_genres_limit]

        status_counts = Counter(entry.status for entry in entries)
        status_breakdown: list[tuple[AnimeStatus, int, float]] = []
        for status in AnimeStatus:
            count = status_counts[status]
            pct = round((count / total_anime) * 100.0, 1) if total_anime > 0 else 0.0
            status_breakdown.append((status, count, pct))

        # Standard MAL/AniList estimate: ~24 minutes per episode watched.
        estimated_watch_hours = round((total_episodes * 24.0) / 60.0, 1)
        completion_rate = (
            round((status_counts[AnimeStatus.COMPLETED] / total_anime) * 100.0, 1)
            if total_anime > 0
            else 0.0
        )

        return StatisticsSummary(
            total_anime=total_anime,
            anime_count=anime_count,
            manga_count=manga_count,
            total_episodes_watched=total_episodes,
            total_chapters_read=total_chapters,
            total_rewatches=total_rewatches,
            estimated_watch_hours=estimated_watch_hours,
            completion_rate=completion_rate,
            average_rating=avg_rating,
            rated_count=len(ratings),
            favorites_count=favorites_count,
            ongoing_count=ongoing_count,
            favorite_genres=favorite_genres,
            status_breakdown=status_breakdown,
            score_distribution=score_distribution,
        )

    def get_recommendation_profile(
        self,
    ) -> tuple[list[tuple[MediaType, str]], list[str], set[tuple[MediaType, str]]]:
        """Build seed titles, weighted top genres, and exclusion keys from the user's library."""
        entries = self.db.list_anime()
        exclude_keys = {
            (entry.media_type, normalize_title_key(entry.title))
            for entry in entries
            if normalize_title_key(entry.title)
        }
        exclude_keys.update(self.db.list_dismissed_recommendation_keys())

        scored_seeds: list[tuple[float, MediaType, str]] = []
        genre_weights: Counter[str] = Counter()
        genre_names: dict[str, str] = {}

        for entry in entries:
            if entry.status == AnimeStatus.DROPPED:
                continue
            weight = 1.0
            if entry.is_favorite:
                weight += 3.0
            if entry.personal_rating is not None:
                if entry.personal_rating < 6.0:
                    continue
                weight += entry.personal_rating / 2.5
            if entry.status in (AnimeStatus.COMPLETED, AnimeStatus.WATCHING):
                weight += 1.0

            scored_seeds.append((weight, entry.media_type, entry.title))
            for genre in entry.genres_list:
                key = genre.lower()
                genre_names.setdefault(key, genre)
                genre_weights[key] += weight

        scored_seeds.sort(key=lambda item: (-item[0], item[2].lower()))
        seed_entries = [(mtype, title) for _w, mtype, title in scored_seeds]
        top_genres = [
            genre_names[key]
            for key, _score in sorted(genre_weights.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
        ]
        return seed_entries, top_genres, exclude_keys

    def dismiss_recommendation(self, media_type: MediaType, title: str) -> None:
        """Mark a recommendation as not interested so it stays hidden."""
        key = normalize_title_key(title)
        if not key:
            return
        self.db.add_dismissed_recommendation(
            media_type=media_type,
            title_key=key,
            title=title.strip(),
        )

    def count_dismissed_recommendations(self) -> int:
        """Return total number of dismissed recommendations."""
        return self.db.count_dismissed_recommendations()

    def clear_dismissed_recommendations(self) -> int:
        """Clear all dismissed recommendations so they can appear again."""
        return self.db.clear_dismissed_recommendations()
