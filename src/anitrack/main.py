"""Application entry point for AniTrack."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from anitrack.database import AnimeDatabase
from anitrack.sample_data import seed_sample_data
from anitrack.service import AnimeService
from anitrack.ui.app import AniTrackApp


def get_project_root() -> Path:
    """Resolve the repository root directory containing `data/`."""
    return Path(__file__).resolve().parents[2]


def create_service(data_dir: Optional[Path] = None) -> tuple[AnimeService, Path]:
    """Initialize SQLite storage and seed sample entries on very first launch."""
    base_dir = data_dir if data_dir is not None else get_project_root() / "data"
    base_dir.mkdir(parents=True, exist_ok=True)

    db_path = base_dir / "anitrack.db"
    covers_dir = base_dir / "sample_covers"
    is_first_launch = not db_path.exists()

    database = AnimeDatabase(db_path)
    service = AnimeService(database)

    if is_first_launch:
        seed_sample_data(service, covers_dir, only_if_empty=True)

    return service, covers_dir


def main() -> None:
    """Launch the AniTrack desktop application."""
    service, covers_dir = create_service()
    app = AniTrackApp(service=service, covers_dir=covers_dir)
    app.mainloop()


if __name__ == "__main__":
    main()
