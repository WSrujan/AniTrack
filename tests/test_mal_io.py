"""Automated tests for MyAnimeList (MAL) XML and JSON import/export."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from anitrack.database import AnimeDatabase  # noqa: E402
from anitrack.mal_io import (  # noqa: E402
    export_to_csv,
    export_to_json,
    export_to_mal_xml,
    import_from_file,
    parse_mal_xml,
)
from anitrack.models import AnimeStatus, MediaType, ValidationError  # noqa: E402
from anitrack.service import AnimeService  # noqa: E402


class TestMalImportExport(unittest.TestCase):
    """Tests for MAL XML/JSON roundtrips, XXE rejection, and bulk import."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self._tmp_dir.name)
        self.db = AnimeDatabase(self.base_dir / "mal_io.db")
        self.service = AnimeService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self._tmp_dir.cleanup()

    def test_mal_xml_export_and_import_roundtrip(self) -> None:
        self.service.add_anime(
            title="Steins;Gate",
            media_type=MediaType.ANIME,
            genre="Sci-Fi, Thriller",
            release_year=2011,
            total_episodes=24,
            watched_episodes=24,
            status=AnimeStatus.COMPLETED,
            personal_rating=10.0,
            notes="El Psy Kongroo",
            is_favorite=True,
            rewatch_count=2,
            start_date="2025-01-02",
            finish_date="2025-01-10",
        )
        self.service.add_anime(
            title="Vagabond",
            media_type=MediaType.MANGA,
            genre="Action, Drama",
            total_episodes=327,
            watched_episodes=120,
            status=AnimeStatus.WATCHING,
            personal_rating=9.0,
            rewatch_count=1,
            start_date="2026-02-01",
        )

        xml_path = self.base_dir / "export.xml"
        exported_count = export_to_mal_xml(self.service.list_anime(), xml_path)
        self.assertEqual(exported_count, 2)

        parsed = import_from_file(xml_path)
        self.assertEqual(len(parsed), 2)
        by_key = {(e.media_type, e.title): e for e in parsed}

        sg = by_key[(MediaType.ANIME, "Steins;Gate")]
        self.assertEqual(sg.status, AnimeStatus.COMPLETED)
        self.assertEqual(sg.rewatch_count, 2)
        self.assertEqual(sg.start_date, "2025-01-02")
        self.assertEqual(sg.finish_date, "2025-01-10")
        self.assertTrue(sg.is_favorite)

        vag = by_key[(MediaType.MANGA, "Vagabond")]
        self.assertEqual(vag.status, AnimeStatus.WATCHING)
        self.assertEqual(vag.watched_episodes, 120)
        self.assertEqual(vag.rewatch_count, 1)

        # Importing into a fresh DB skips duplicates on second import
        fresh_db = AnimeDatabase(self.base_dir / "target.db")
        fresh_service = AnimeService(fresh_db)
        imported, skipped = fresh_service.import_entries(parsed)
        self.assertEqual((imported, skipped), (2, 0))
        imported2, skipped2 = fresh_service.import_entries(parsed)
        self.assertEqual((imported2, skipped2), (0, 2))
        fresh_db.close()

    def test_json_export_and_import_roundtrip(self) -> None:
        self.service.add_anime(
            title="Odd Taxi",
            media_type=MediaType.ANIME,
            total_episodes=13,
            watched_episodes=13,
            personal_rating=9.0,
        )
        json_path = self.base_dir / "backup.json"
        self.assertEqual(export_to_json(self.service.list_anime(), json_path), 1)
        parsed = import_from_file(json_path)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].title, "Odd Taxi")
        self.assertEqual(parsed[0].personal_rating, 9.0)

    def test_xml_rejects_doctype_and_entity_xxe_payloads(self) -> None:
        xxe = """<?xml version="1.0"?>
        <!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>
        <myanimelist><anime><series_title>&xxe;</series_title></anime></myanimelist>
        """
        with self.assertRaises(ValidationError):
            parse_mal_xml(xxe)

    def test_csv_export_escapes_formula_injection(self) -> None:
        self.service.add_anime(
            title="=CMD('calc')",
            notes="+SUM(A1:A2)",
            genre="-Action",
        )
        csv_path = self.base_dir / "export.csv"
        count = export_to_csv(self.service.list_anime(), csv_path)
        self.assertEqual(count, 1)
        content = csv_path.read_text(encoding="utf-8-sig")
        self.assertIn("'=CMD('calc')", content)
        self.assertIn("'+SUM(A1:A2)", content)
        self.assertIn("'-Action", content)


if __name__ == "__main__":
    unittest.main()
