# AniTrack

A modern, offline-first Windows desktop application for personal **anime and manga** tracking and library management, built with **Python**, **CustomTkinter**, and **SQLite**.

---

## Features

### Dashboard
- **Library Overview**: Total library count (`Anime` and `Manga`), episodes watched & chapters read, and starred favorites.
- **Status Summary Cards**: Live counts for **Watching**, **Completed**, **Planned**, **On Hold**, and **Dropped** (clickable to jump straight to the filtered Library view).
- **Recently Updated**: Quick-access cards for your most recently modified titles with inline `+1` / `−1` progress controls.

### Library (Anime & Manga)
- **Full CRUD Management**: Add, edit, and delete anime or manga entries with confirmation dialogs before removal.
- **MAL-Style Metadata**: Store media type (`Anime` / `Manga`), title, genres, release year, total & completed episodes/chapters, status, personal rating (`0.0–10.0`), rewatch/reread counter, start & finish dates, local cover image, favorite flag, and personal notes.
- **Cards & Compact List Modes**: Toggle between visual cover cards and dense single-line MAL-style rows, with batched loading for large libraries.
- **MAL XML, JSON & CSV Import/Export**: Safely import or back up your Anime & Manga lists in standard MyAnimeList `.xml` or portable `.json` formats, or export formula-safe `.csv` spreadsheets.
- **Keyboard Shortcuts**: `Ctrl+F` (search), `Ctrl+N` (add entry), and `Ctrl+1`–`Ctrl+5` (switch tabs).
- **Smart Progress Tracking**:
  - Increase (`+1`) or decrease (`−1`) episodes or chapters directly from cards, or adjust status/score directly inside the Detail modal.
  - Automatically marks entries as **Completed** (and populates finish date) when all known episodes/chapters are finished, and prevents accidental duplicate additions.
  - Supports **ongoing** anime & manga with unknown totals (`? eps` / `? ch`).
- **Search, Filter & Sort**: Filter by media type (`All Types`, `Anime`, `Manga`), status, genre, or favorites with one-click filter reset; search by title, genre, or notes; sort by recently updated, title, rating, progress %, or release year.

### Statistics
- **Progress, Watch Time, Rewatches & Ratings**: Episodes watched, estimated watch hours (`~24 min/ep`), chapters read, completion rate, total rewatches/rereads, and mean personal rating.
- **Score Distribution (10 → 1)**: Visual bar chart showing your personal rating spread.
- **Status Breakdown**: Visual progress bars and percentages for every watching status.
- **Favorite Genres**: Top genres ranked by library representation.

### Discover & Recommendations (Multi-Source)
- **Multi-Source Catalog**: Aggregates **AniList**, **Kitsu**, **Shikimori**, and **Jikan (MyAnimeList)** concurrently with 5-minute TTL caching, infinite scroll, and automatic cross-source deduplication (no API key required).
- **MAL Browse Modes & Live Airing Countdowns**: Switch between **Anime** and **Manga** and browse **Airing / Publishing** (with live `Ep N in Xd Yh` countdowns), **Released**, **Top Ranked** (`#1`, `#2`, ...), and **Seasonal** (`Winter/Spring/Summer/Fall + Year`) charts with genre filtering and sorting.
- **Personalized Recommendations ("For You")**: Recommends Anime and Manga based on your favorite titles and top genres with explicit **Want to Watch / Want to Read** and persistent **Not Interested** controls.
- **Detailed Info Modals & One-Click Add**: Click any cover, title, or **Info / Details** button for full synopses, format, season, studio/author, ratings, and notes; add anime straight to **Watching / Watched / Next to Watch** or manga to **Reading / Read / Next to Read**.

### User Interface
- **Dark & Light Themes**: Sleek dark mode with purple accents by default, plus an instant light mode toggle in the sidebar.
- **Responsive Desktop Layout**: Card grid and panels adapt smoothly when resizing the window.
- **Clean Personal Start**: Starts with an empty personal library (`data/anitrack.db`) ready for your own collection, while remaining fully functional offline for managing your saved library.

---

## Tech Stack

- **Language**: Python 3.11+ (tested on Python 3.14 on native Windows)
- **GUI Framework**: [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter)
- **Image Processing**: [Pillow](https://python-pillow.org/)
- **Database**: SQLite (`sqlite3` standard library) with parameterized queries
- **Testing**: `unittest` standard library + GitHub Actions CI

---

## Installation & Usage (Windows)

> **Prerequisites**: Native Windows with Python 3.11 or newer installed (no WSL required).

1. **Clone the repository**
   ```powershell
   git clone https://github.com/WSrujan/AniTrack.git
   cd AniTrack
   ```

2. **Create and activate a virtual environment**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Launch AniTrack**
   ```powershell
   python run.py
   ```
   AniTrack creates an empty local SQLite database at `data/anitrack.db` (ignored by Git), ready for you to add anime manually or import directly from **Discover**.

---

## Running Automated Tests

Run the unit test suite covering SQLite persistence, parameterized query safety, input validation, episode auto-completion, ongoing anime handling, and statistics aggregation:

```powershell
python -m unittest discover -s tests -v
```

---

## Project Structure

```text
AniTrack/
├── .github/
│   └── workflows/
│       └── tests.yml              # GitHub Actions CI for automated testing
├── data/
│   └── .gitkeep                   # Runtime SQLite DB & local covers live here (gitignored)
├── src/
│   └── anitrack/
│       ├── __init__.py            # Package metadata and version
│       ├── main.py                # Service initialization and app launcher
│       ├── models.py              # Dataclasses, enums, and input validation
│       ├── database.py            # Pooled SQLite WAL schema, bulk insert, and parameterized queries
│       ├── service.py             # Business logic, progress/rewatch rules, and statistics
│       ├── mal_io.py              # XXE-safe MyAnimeList XML & JSON import/export
│       ├── catalog.py             # Multi-source GraphQL/REST catalog client with TTL cache
│       └── ui/
│           ├── app.py             # Main CTk window, sidebar navigation, theme switch
│           ├── theme.py           # Dark/Light purple palettes & safe cover loader
│           ├── components/
│           │   ├── anime_card.py  # Cover card with progress bar and quick controls
│           │   ├── dialogs.py     # Add/Edit form modal and Delete confirmation modal
│           │   ├── empty_state.py # Helpful empty-state widget
│           │   └── stat_card.py   # Reusable KPI summary card
│           └── views/
│               ├── dashboard_view.py       # Overview KPIs and recently updated entries
│               ├── library_view.py         # Search, filter, sort, and responsive card grid
│               ├── discover_view.py        # Multi-source airing & released catalog browser
│               ├── recommendations_view.py # Personalized Anime & Manga recommendations
│               └── statistics_view.py      # Watch stats, status bars, and top genres
├── tests/
│   ├── test_catalog.py            # Catalog parser, TTL cache, and API error-handling tests
│   ├── test_database.py           # Database CRUD, filtering, sorting, SQL safety tests
│   ├── test_mal_io.py             # MyAnimeList XML/JSON import/export & XXE safety tests
│   └── test_service.py            # Progress tracking, validation, and analytics tests
├── .gitignore
├── LICENSE                        # MIT License
├── README.md
├── requirements.txt
└── run.py                         # Top-level launcher (`python run.py`)
```

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
