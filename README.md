# AniTrack

A modern, offline-first Windows desktop application for personal anime tracking and library management, built with **Python**, **CustomTkinter**, and **SQLite**.

---

## Features

### Dashboard
- **Library Overview**: Total anime count, cumulative episodes watched, and starred favorites.
- **Status Summary Cards**: Live counts for **Watching**, **Completed**, **Planned**, **On Hold**, and **Dropped** (clickable to jump straight to the filtered Library view).
- **Recently Updated**: Quick-access cards for your most recently modified series with inline `+1` / `−1` episode controls.

### Anime Library
- **Full CRUD Management**: Add, edit, and delete anime with confirmation dialogs before removal.
- **Rich Metadata**: Store title, genres, release year, total & watched episodes, watching status, personal rating (`0.0–10.0`), local cover image, favorite flag, and personal notes.
- **Smart Episode Progress**:
  - Increase (`+1`) or decrease (`−1`) episode progress directly from cards.
  - Automatically marks an anime as **Completed** when all known episodes have been watched.
  - Supports **ongoing anime** with an unknown total episode count (`? eps`).
- **Search, Filter & Sort**: Search by title, genre, or notes; filter by watching status, genre, or favorites; sort by recently updated, title, rating, progress %, or release year.
- **Graceful Cover Handling**: Automatically generates clean offline placeholder artwork if a cover image is missing or unreadable.

### Statistics
- **Watch Totals & Ratings**: Total episodes watched and average personal rating across rated titles.
- **Status Breakdown**: Visual progress bars and percentages for every watching status.
- **Favorite Genres**: Top genres ranked by library representation.

### Discover (Airing & Released Anime)
- **Currently Airing & Released Catalog**: Browse live currently airing (`RELEASING`) and finished/released (`FINISHED`) anime via AniList's public GraphQL API (no API key required).
- **Search & Sort**: Search by title and sort by Trending, Most Popular, Highest Rated, or Newest.
- **One-Click Add**: Add any discovered anime straight to **Watching**, **Watched** (Completed), or **Next to Watch** (Planned), automatically caching its cover art locally for offline use.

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
│       ├── database.py            # SQLite schema and parameterized CRUD queries
│       ├── service.py             # Business logic, progress rules, and statistics
│       ├── catalog.py             # AniList public GraphQL client (airing & released)
│       └── ui/
│           ├── app.py             # Main CTk window, sidebar navigation, theme switch
│           ├── theme.py           # Dark/Light purple palettes & safe cover loader
│           ├── components/
│           │   ├── anime_card.py  # Cover card with progress bar and quick controls
│           │   ├── dialogs.py     # Add/Edit form modal and Delete confirmation modal
│           │   ├── empty_state.py # Helpful empty-state widget
│           │   └── stat_card.py   # Reusable KPI summary card
│           └── views/
│               ├── dashboard_view.py   # Overview KPIs and recently updated entries
│               ├── library_view.py     # Search, filter, sort, and responsive card grid
│               ├── discover_view.py    # Currently airing & released catalog browser
│               └── statistics_view.py  # Watch stats, status bars, and top genres
├── tests/
│   ├── test_catalog.py            # Catalog parser and API error-handling tests
│   ├── test_database.py           # Database CRUD, filtering, sorting, SQL safety tests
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
