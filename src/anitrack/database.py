"""SQLite persistence layer for AniTrack using parameterized queries."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from anitrack.models import Anime, AnimeStatus, MediaType, SortOption


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format with microsecond precision."""
    return datetime.now(timezone.utc).isoformat()


# Whitelisted ORDER BY expressions keyed by SortOption so no dynamic SQL is built from user text.
_SORT_CLAUSES: dict[SortOption, str] = {
    SortOption.RECENTLY_UPDATED: "updated_at DESC, id DESC",
    SortOption.TITLE_ASC: "LOWER(title) ASC, id ASC",
    SortOption.RATING_DESC: "CASE WHEN personal_rating IS NULL THEN 1 ELSE 0 END, personal_rating DESC, LOWER(title) ASC",
    SortOption.PROGRESS_DESC: (
        "CASE WHEN total_episodes IS NULL OR total_episodes = 0 THEN -1.0 "
        "ELSE CAST(watched_episodes AS REAL) / total_episodes END DESC, "
        "watched_episodes DESC, LOWER(title) ASC"
    ),
    SortOption.YEAR_DESC: "CASE WHEN release_year IS NULL THEN 1 ELSE 0 END, release_year DESC, LOWER(title) ASC",
}


class AnimeDatabase:
    """Encapsulates all SQLite schema setup and parameterized CRUD operations."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._lock = threading.Lock()

    @staticmethod
    def _escape_like(value: str) -> str:
        """Escape SQL LIKE wildcards so user text matches literally."""
        return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def _get_connection(self) -> sqlite3.Connection:
        """Return a thread-local pooled SQLite connection tuned for desktop performance."""
        conn: Optional[sqlite3.Connection] = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA secure_delete = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA cache_size = -16000;")
            conn.execute("PRAGMA temp_store = MEMORY;")
            self._local.conn = conn
            with self._lock:
                self._connections.append(conn)
        return conn

    def close(self) -> None:
        """Close all pooled SQLite connections cleanly."""
        with self._lock:
            for conn in self._connections:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            self._connections.clear()
            self._local = threading.local()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a pooled SQLite connection inside a commit/rollback transaction."""
        conn = self._get_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def initialize(self) -> None:
        """Create required database tables, migrations, and indexes if missing."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS anime (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    media_type TEXT NOT NULL DEFAULT 'Anime'
                        CHECK (media_type IN ('Anime', 'Manga')),
                    genre TEXT NOT NULL DEFAULT '',
                    release_year INTEGER,
                    total_episodes INTEGER,
                    watched_episodes INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'Planned'
                        CHECK (status IN ('Watching', 'Completed', 'Planned', 'On Hold', 'Dropped')),
                    personal_rating REAL,
                    cover_image TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    is_favorite INTEGER NOT NULL DEFAULT 0,
                    rewatch_count INTEGER NOT NULL DEFAULT 0,
                    start_date TEXT NOT NULL DEFAULT '',
                    finish_date TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            # Migrate existing databases created prior to newer columns.
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(anime);").fetchall()
            }
            if "media_type" not in columns:
                conn.execute(
                    """
                    ALTER TABLE anime
                    ADD COLUMN media_type TEXT NOT NULL DEFAULT 'Anime'
                        CHECK (media_type IN ('Anime', 'Manga'));
                    """
                )
            if "rewatch_count" not in columns:
                conn.execute(
                    "ALTER TABLE anime ADD COLUMN rewatch_count INTEGER NOT NULL DEFAULT 0;"
                )
            if "start_date" not in columns:
                conn.execute(
                    "ALTER TABLE anime ADD COLUMN start_date TEXT NOT NULL DEFAULT '';"
                )
            if "finish_date" not in columns:
                conn.execute(
                    "ALTER TABLE anime ADD COLUMN finish_date TEXT NOT NULL DEFAULT '';"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_anime_status ON anime(status);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_anime_media_type ON anime(media_type);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_anime_updated_at ON anime(updated_at DESC);"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS dismissed_recommendations (
                    media_type TEXT NOT NULL CHECK (media_type IN ('Anime', 'Manga')),
                    title_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    dismissed_at TEXT NOT NULL,
                    PRIMARY KEY (media_type, title_key)
                );
                """
            )

    @staticmethod
    def _row_to_anime(row: sqlite3.Row) -> Anime:
        """Convert a SQLite row mapping into an Anime dataclass."""
        keys = row.keys()
        raw_media = row["media_type"] if "media_type" in keys else MediaType.ANIME.value
        return Anime(
            id=row["id"],
            title=row["title"],
            media_type=MediaType(raw_media),
            genre=row["genre"],
            release_year=row["release_year"],
            total_episodes=row["total_episodes"],
            watched_episodes=row["watched_episodes"],
            status=AnimeStatus(row["status"]),
            personal_rating=row["personal_rating"],
            cover_image=row["cover_image"],
            notes=row["notes"],
            is_favorite=bool(row["is_favorite"]),
            rewatch_count=int(row["rewatch_count"]) if "rewatch_count" in keys else 0,
            start_date=str(row["start_date"]) if "start_date" in keys else "",
            finish_date=str(row["finish_date"]) if "finish_date" in keys else "",
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def insert_anime(self, anime: Anime) -> Anime:
        """Insert a new anime or manga record and return it with assigned id and timestamps."""
        now = utc_now_iso()
        created_at = anime.created_at or now
        updated_at = anime.updated_at or now

        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO anime (
                    title, media_type, genre, release_year, total_episodes, watched_episodes,
                    status, personal_rating, cover_image, notes, is_favorite,
                    rewatch_count, start_date, finish_date, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    anime.title,
                    anime.media_type.value,
                    anime.genre,
                    anime.release_year,
                    anime.total_episodes,
                    anime.watched_episodes,
                    anime.status.value,
                    anime.personal_rating,
                    anime.cover_image,
                    anime.notes,
                    int(anime.is_favorite),
                    anime.rewatch_count,
                    anime.start_date,
                    anime.finish_date,
                    created_at,
                    updated_at,
                ),
            )
            new_id = cursor.lastrowid

        created = self.get_anime(int(new_id))
        if created is None:  # pragma: no cover - defensive guard
            raise RuntimeError("Failed to load newly inserted anime record.")
        return created

    def insert_many(self, entries: list[Anime]) -> int:
        """Bulk-insert multiple anime/manga entries inside a single SQLite transaction."""
        if not entries:
            return 0
        now = utc_now_iso()
        rows = [
            (
                entry.title,
                entry.media_type.value,
                entry.genre,
                entry.release_year,
                entry.total_episodes,
                entry.watched_episodes,
                entry.status.value,
                entry.personal_rating,
                entry.cover_image,
                entry.notes,
                int(entry.is_favorite),
                entry.rewatch_count,
                entry.start_date,
                entry.finish_date,
                entry.created_at or now,
                entry.updated_at or now,
            )
            for entry in entries
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO anime (
                    title, media_type, genre, release_year, total_episodes, watched_episodes,
                    status, personal_rating, cover_image, notes, is_favorite,
                    rewatch_count, start_date, finish_date, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                rows,
            )
        return len(rows)

    def list_raw_genres(self) -> list[str]:
        """Fetch only non-empty genre strings for fast dropdown population."""
        with self._connect() as conn:
            rows = conn.execute("SELECT genre FROM anime WHERE genre != '';").fetchall()
        return [str(row["genre"]) for row in rows]

    def get_anime(self, anime_id: int) -> Optional[Anime]:
        """Fetch a single anime record by ID, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM anime WHERE id = ?;",
                (anime_id,),
            ).fetchone()
        return None if row is None else self._row_to_anime(row)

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
        """Return entries matching optional filters, sorted by a whitelisted sort mode."""
        clauses: list[str] = []
        params: list[object] = []

        clean_query = search_query.strip()
        if clean_query:
            pattern = f"%{self._escape_like(clean_query)}%"
            clauses.append("(title LIKE ? ESCAPE '\\' OR genre LIKE ? ESCAPE '\\' OR notes LIKE ? ESCAPE '\\')")
            params.extend([pattern, pattern, pattern])

        if media_type is not None:
            clauses.append("media_type = ?")
            params.append(media_type.value)

        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)

        clean_genre = genre.strip()
        if clean_genre and clean_genre.lower() != "all":
            clauses.append("LOWER(genre) LIKE ? ESCAPE '\\'")
            params.append(f"%{self._escape_like(clean_genre.lower())}%")

        if favorites_only:
            clauses.append("is_favorite = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        order_sql = _SORT_CLAUSES.get(sort_by, _SORT_CLAUSES[SortOption.RECENTLY_UPDATED])

        query = f"SELECT * FROM anime {where_sql} ORDER BY {order_sql};"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_anime(row) for row in rows]

    def update_anime(self, anime: Anime) -> Anime:
        """Persist updates to an existing anime record and refresh its updated_at timestamp."""
        if anime.id is None:
            raise ValueError("Cannot update an anime record without an id.")

        updated_at = utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE anime
                SET title = ?,
                    media_type = ?,
                    genre = ?,
                    release_year = ?,
                    total_episodes = ?,
                    watched_episodes = ?,
                    status = ?,
                    personal_rating = ?,
                    cover_image = ?,
                    notes = ?,
                    is_favorite = ?,
                    rewatch_count = ?,
                    start_date = ?,
                    finish_date = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    anime.title,
                    anime.media_type.value,
                    anime.genre,
                    anime.release_year,
                    anime.total_episodes,
                    anime.watched_episodes,
                    anime.status.value,
                    anime.personal_rating,
                    anime.cover_image,
                    anime.notes,
                    int(anime.is_favorite),
                    anime.rewatch_count,
                    anime.start_date,
                    anime.finish_date,
                    updated_at,
                    anime.id,
                ),
            )
            if cursor.rowcount == 0:
                raise LookupError(f"Anime with id={anime.id} was not found.")

        updated = self.get_anime(anime.id)
        if updated is None:  # pragma: no cover - defensive guard
            raise RuntimeError("Failed to reload updated anime record.")
        return updated

    def update_cover_image_if_empty(self, anime_id: int, cover_image: str) -> bool:
        """Atomically attach a downloaded cover path if none is currently set."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE anime
                SET cover_image = ?
                WHERE id = ? AND cover_image = '';
                """,
                (cover_image, anime_id),
            )
            return cursor.rowcount > 0

    def delete_anime(self, anime_id: int) -> bool:
        """Delete an anime record by ID. Return True if a row was removed."""
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM anime WHERE id = ?;",
                (anime_id,),
            )
            return cursor.rowcount > 0

    def count_anime(self) -> int:
        """Return total number of anime entries stored in the library."""
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS total FROM anime;").fetchone()
        return int(row["total"]) if row is not None else 0

    def clear_all(self) -> None:
        """Remove all anime entries from the database."""
        with self._connect() as conn:
            conn.execute("DELETE FROM anime;")

    def add_dismissed_recommendation(
        self,
        *,
        media_type: MediaType,
        title_key: str,
        title: str,
    ) -> None:
        """Persist a dismissed recommendation so it stays hidden across sessions."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO dismissed_recommendations (
                    media_type, title_key, title, dismissed_at
                )
                VALUES (?, ?, ?, ?);
                """,
                (media_type.value, title_key, title, utc_now_iso()),
            )

    def list_dismissed_recommendation_keys(self) -> set[tuple[MediaType, str]]:
        """Return all `(media_type, title_key)` pairs dismissed by the user."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT media_type, title_key FROM dismissed_recommendations;"
            ).fetchall()
        return {
            (MediaType(row["media_type"]), str(row["title_key"]))
            for row in rows
        }

    def count_dismissed_recommendations(self) -> int:
        """Return number of dismissed recommendation entries."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total FROM dismissed_recommendations;"
            ).fetchone()
        return int(row["total"]) if row is not None else 0

    def clear_dismissed_recommendations(self) -> int:
        """Restore all dismissed recommendations and return the number cleared."""
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM dismissed_recommendations;")
            return cursor.rowcount
