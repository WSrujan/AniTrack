"""Application entry point for AniTrack."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from anitrack.database import AnimeDatabase
from anitrack.service import AnimeService
from anitrack.ui.app import AniTrackApp


def get_project_root() -> Path:
    """Resolve the repository root directory containing `data/`."""
    return Path(__file__).resolve().parents[2]


def create_service(data_dir: Optional[Path] = None) -> tuple[AnimeService, Path]:
    """Initialize SQLite storage and local cover cache directory."""
    base_dir = data_dir if data_dir is not None else get_project_root() / "data"
    base_dir.mkdir(parents=True, exist_ok=True)

    db_path = base_dir / "anitrack.db"
    covers_dir = base_dir / "covers"
    covers_dir.mkdir(parents=True, exist_ok=True)

    database = AnimeDatabase(db_path)
    service = AnimeService(database)
    return service, covers_dir


def main() -> None:
    """Launch the AniTrack desktop application."""
    service, covers_dir = create_service()
    app = AniTrackApp(service=service, covers_dir=covers_dir)
    app.mainloop()


if __name__ == "__main__":
    main()
