"""Main application window, sidebar navigation, and controller logic for AniTrack."""

from __future__ import annotations

from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

import customtkinter as ctk

from anitrack import __app_name__, __version__
from anitrack.mal_io import export_to_csv, export_to_json, export_to_mal_xml, import_from_file
from anitrack.models import Anime, AnimeStatus, ValidationError
from anitrack.service import AnimeService
from anitrack.ui.components.dialogs import AnimeFormDialog, ConfirmDeleteDialog, LibraryDetailDialog
from anitrack.ui.theme import PALETTE
from anitrack.ui.views.dashboard_view import DashboardView
from anitrack.ui.views.discover_view import DiscoverView
from anitrack.ui.views.library_view import LibraryView
from anitrack.ui.views.recommendations_view import RecommendationsView
from anitrack.ui.views.statistics_view import StatisticsView


class AniTrackApp(ctk.CTk):
    """Top-level CustomTkinter window hosting sidebar navigation and app views."""

    def __init__(self, service: AnimeService, covers_dir: Path) -> None:
        super().__init__(fg_color=PALETTE["bg_window"])
        self._service = service
        self._covers_dir = covers_dir
        self._active_view_name = "dashboard"
        self._dirty_views: set[str] = set()

        ctk.set_appearance_mode("Dark")

        self.title(f"{__app_name__} — Anime & Manga Library")
        self.geometry("1240x780")
        self.minsize(920, 620)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main_views()
        self._bind_shortcuts()
        self._switch_view("dashboard")

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-n>", lambda _e: self._open_add_dialog())
        self.bind("<Control-f>", lambda _e: self._focus_active_search())
        self.bind("<Control-Key-1>", lambda _e: self._switch_view("dashboard"))
        self.bind("<Control-Key-2>", lambda _e: self._switch_view("library"))
        self.bind("<Control-Key-3>", lambda _e: self._switch_view("discover"))
        self.bind("<Control-Key-4>", lambda _e: self._switch_view("recommendations"))
        self.bind("<Control-Key-5>", lambda _e: self._switch_view("statistics"))

    def _focus_active_search(self) -> None:
        if self._active_view_name == "discover":
            self._discover_view._search_entry.focus_set()
        else:
            self._switch_view("library")
            self._library_view._search_entry.focus_set()

    def _build_sidebar(self) -> None:
        self._sidebar = ctk.CTkFrame(
            self,
            width=226,
            fg_color=PALETTE["bg_sidebar"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=0,
        )
        self._sidebar.grid(row=0, column=0, sticky="nsew")
        self._sidebar.grid_propagate(False)
        self._sidebar.grid_rowconfigure(7, weight=1)
        self._sidebar.grid_columnconfigure(0, weight=1)

        # Brand block
        brand = ctk.CTkFrame(self._sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(22, 18))

        badge = ctk.CTkLabel(
            brand,
            text="✦",
            width=36,
            height=36,
            corner_radius=10,
            fg_color=PALETTE["accent"],
            text_color="#FFFFFF",
            font=ctk.CTkFont(size=18, weight="bold"),
        )
        badge.pack(side="left", padx=(0, 10))

        brand_text = ctk.CTkFrame(brand, fg_color="transparent")
        brand_text.pack(side="left", fill="x")

        ctk.CTkLabel(
            brand_text,
            text=__app_name__,
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            brand_text,
            text="Anime & Manga",
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["accent_text"],
            anchor="w",
        ).pack(anchor="w")

        # Navigation buttons
        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_items = [
            ("dashboard", "  Dashboard"),
            ("library", "  Library"),
            ("discover", "  Discover"),
            ("recommendations", "  For You"),
            ("statistics", "  Statistics"),
        ]
        for idx, (key, label) in enumerate(nav_items, start=1):
            btn = ctk.CTkButton(
                self._sidebar,
                text=label,
                height=40,
                corner_radius=10,
                anchor="w",
                font=ctk.CTkFont(size=14, weight="bold"),
                command=lambda target=key: self._switch_view(target),
            )
            btn.grid(row=idx, column=0, sticky="ew", padx=14, pady=4)
            self._nav_buttons[key] = btn

        # Quick add button
        ctk.CTkButton(
            self._sidebar,
            text="+ Add Entry",
            height=40,
            corner_radius=10,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._open_add_dialog,
        ).grid(row=6, column=0, sticky="ew", padx=14, pady=(16, 8))

        # Sidebar footer: Theme switch + version info
        footer = ctk.CTkFrame(
            self._sidebar,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=12,
        )
        footer.grid(row=8, column=0, sticky="ew", padx=14, pady=16)
        footer.grid_columnconfigure(0, weight=1)

        self._dark_mode_var = ctk.BooleanVar(value=True)
        self._theme_switch = ctk.CTkSwitch(
            footer,
            text="Dark Theme",
            variable=self._dark_mode_var,
            command=self._toggle_theme,
            progress_color=PALETTE["accent"],
            button_color=PALETTE["text_primary"],
            text_color=PALETTE["text_primary"],
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self._theme_switch.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        ctk.CTkLabel(
            footer,
            text=f"v{__version__} • Local SQLite",
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=12, pady=(0, 10))

    def _build_main_views(self) -> None:
        self._content_frame = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self._content_frame.grid(row=0, column=1, sticky="nsew")
        self._content_frame.grid_rowconfigure(0, weight=1)
        self._content_frame.grid_columnconfigure(0, weight=1)

        self._dashboard_view = DashboardView(
            self._content_frame,
            service=self._service,
            on_add_anime=self._open_add_dialog,
            on_edit_anime=self._open_edit_dialog,
            on_delete_anime=self._open_delete_dialog,
            on_details=self._open_detail_dialog,
            on_increment_episode=self._handle_increment_episode,
            on_toggle_favorite=self._handle_toggle_favorite,
            on_open_status=self._open_library_with_status,
            on_open_discover=lambda: self._switch_view("discover"),
        )
        self._library_view = LibraryView(
            self._content_frame,
            service=self._service,
            on_add_anime=self._open_add_dialog,
            on_edit_anime=self._open_edit_dialog,
            on_delete_anime=self._open_delete_dialog,
            on_details=self._open_detail_dialog,
            on_increment_episode=self._handle_increment_episode,
            on_toggle_favorite=self._handle_toggle_favorite,
            on_open_discover=lambda: self._switch_view("discover"),
            on_import_library=self._handle_import_library,
            on_export_library=self._handle_export_library,
        )
        self._discover_view = DiscoverView(
            self._content_frame,
            service=self._service,
            covers_dir=self._covers_dir,
            on_library_changed=self._refresh_all_views,
        )
        self._recommendations_view = RecommendationsView(
            self._content_frame,
            service=self._service,
            covers_dir=self._covers_dir,
            on_library_changed=self._refresh_all_views,
        )
        self._statistics_view = StatisticsView(
            self._content_frame,
            service=self._service,
        )

        self._views = {
            "dashboard": self._dashboard_view,
            "library": self._library_view,
            "discover": self._discover_view,
            "recommendations": self._recommendations_view,
            "statistics": self._statistics_view,
        }

        for view in self._views.values():
            view.grid(row=0, column=0, sticky="nsew")
            view.grid_remove()

    def _switch_view(self, view_name: str) -> None:
        self._active_view_name = view_name
        for name, view in self._views.items():
            if name == view_name:
                view.grid(row=0, column=0, sticky="nsew")
            else:
                view.grid_remove()

        target_view = self._views[view_name]
        if view_name in self._dirty_views or view_name in ("discover", "recommendations"):
            self._dirty_views.discard(view_name)
            target_view.refresh()

        for key, btn in self._nav_buttons.items():
            if key == view_name:
                btn.configure(
                    fg_color=PALETTE["nav_active"],
                    hover_color=PALETTE["accent_hover"],
                    text_color="#FFFFFF",
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    hover_color=PALETTE["nav_hover"],
                    text_color=PALETTE["text_secondary"],
                )

    def _toggle_theme(self) -> None:
        is_dark = self._dark_mode_var.get()
        ctk.set_appearance_mode("Dark" if is_dark else "Light")
        self._theme_switch.configure(text="Dark Theme" if is_dark else "Light Theme")

    def _refresh_all_views(self) -> None:
        # Refresh only the active view immediately to avoid hidden-view flicker/redraws.
        self._views[self._active_view_name].refresh()
        for name in self._views:
            if name != self._active_view_name:
                self._dirty_views.add(name)

    def _open_library_with_status(self, status: AnimeStatus) -> None:
        self._library_view.set_status_filter(status)
        self._dirty_views.discard("library")
        self._switch_view("library")

    def _open_add_dialog(self) -> None:
        def submit(payload: dict[str, Any]) -> None:
            self._service.add_anime(**payload)
            self._refresh_all_views()

        AnimeFormDialog(self, on_submit=submit)

    def _open_edit_dialog(self, anime: Anime) -> None:
        if anime.id is None:
            return
        anime_id = anime.id

        def submit(payload: dict[str, Any]) -> None:
            self._service.update_anime(anime_id, **payload)
            self._refresh_all_views()

        AnimeFormDialog(self, on_submit=submit, anime=anime)

    def _open_delete_dialog(self, anime: Anime) -> None:
        if anime.id is None:
            return
        anime_id = anime.id

        def confirm() -> None:
            try:
                self._service.delete_anime(anime_id)
                self._refresh_all_views()
            except Exception as exc:  # pragma: no cover - defensive UI guard
                messagebox.showerror("Delete Error", f"Could not delete entry: {exc}", parent=self)

        ConfirmDeleteDialog(self, anime_title=anime.title, on_confirm=confirm)

    def _open_detail_dialog(self, anime: Anime) -> None:
        LibraryDetailDialog(
            self,
            anime=anime,
            on_increment=self._handle_increment_episode,
            on_toggle_favorite=self._handle_toggle_favorite,
            on_rewatch=self._handle_increment_rewatch,
            on_quick_update=self._handle_quick_status_score_update,
            on_edit=self._open_edit_dialog,
            on_delete=self._open_delete_dialog,
        )

    def _handle_quick_status_score_update(
        self,
        anime_id: int,
        status: AnimeStatus,
        rating: float | None,
    ) -> Anime | None:
        try:
            entry = self._service.get_anime(anime_id)
            if entry is None:
                return None
            new_watched = entry.watched_episodes
            if status == AnimeStatus.COMPLETED and entry.total_episodes is not None:
                new_watched = entry.total_episodes
            updated = self._service.update_anime(
                anime_id,
                title=entry.title,
                media_type=entry.media_type,
                genre=entry.genre,
                release_year=entry.release_year,
                total_episodes=entry.total_episodes,
                watched_episodes=new_watched,
                status=status,
                personal_rating=rating,
                cover_image=entry.cover_image,
                notes=entry.notes,
                is_favorite=entry.is_favorite,
                rewatch_count=entry.rewatch_count,
                start_date=entry.start_date,
                finish_date=entry.finish_date,
            )
            self._refresh_all_views()
            return updated
        except Exception as exc:  # pragma: no cover - defensive UI guard
            messagebox.showerror("Update Error", f"Could not update entry: {exc}", parent=self)
            return None

    def _handle_increment_rewatch(self, anime_id: int, delta: int) -> Anime | None:
        try:
            updated = self._service.increment_rewatch(anime_id, delta)
            self._refresh_all_views()
            return updated
        except Exception as exc:  # pragma: no cover - defensive UI guard
            messagebox.showerror("Update Error", f"Could not update rewatch count: {exc}", parent=self)
            return None

    def _handle_import_library(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self,
            title="Import MyAnimeList XML or JSON Backup",
            filetypes=[
                ("Supported backups", "*.xml *.json"),
                ("MyAnimeList XML", "*.xml"),
                ("JSON Backup", "*.json"),
            ],
        )
        if not selected:
            return
        try:
            parsed = import_from_file(Path(selected))
            imported, skipped = self._service.import_entries(parsed)
            self._refresh_all_views()
            messagebox.showinfo(
                "Import Complete",
                f"Imported {imported} new entries ({skipped} skipped as duplicates or invalid).",
                parent=self,
            )
        except ValidationError as exc:
            messagebox.showerror("Import Error", str(exc), parent=self)
        except Exception as exc:  # pragma: no cover - defensive UI guard
            messagebox.showerror("Import Error", f"Failed to import file: {exc}", parent=self)

    def _handle_export_library(self) -> None:
        selected = filedialog.asksaveasfilename(
            parent=self,
            title="Export Library (MAL XML, JSON, or CSV)",
            defaultextension=".xml",
            initialfile="anitrack_mal_export.xml",
            filetypes=[
                ("MyAnimeList XML", "*.xml"),
                ("JSON Backup", "*.json"),
                ("CSV Spreadsheet", "*.csv"),
            ],
        )
        if not selected:
            return
        try:
            entries = self._service.list_anime()
            target = Path(selected)
            ext = target.suffix.lower()
            if ext == ".json":
                count = export_to_json(entries, target)
            elif ext == ".csv":
                count = export_to_csv(entries, target)
            else:
                count = export_to_mal_xml(entries, target)
            messagebox.showinfo("Export Complete", f"Exported {count} entries to {target.name}.", parent=self)
        except Exception as exc:  # pragma: no cover - defensive UI guard
            messagebox.showerror("Export Error", f"Failed to export file: {exc}", parent=self)

    def destroy(self) -> None:
        """Close pooled database connections before tearing down the window."""
        try:
            self._service.db.close()
        except Exception:
            pass
        super().destroy()

    def _handle_increment_episode(self, anime_id: int, delta: int) -> Anime | None:
        try:
            updated = self._service.change_episode_progress(anime_id, delta)
            self._refresh_all_views()
            return updated
        except Exception as exc:  # pragma: no cover - defensive UI guard
            messagebox.showerror("Update Error", f"Could not update progress: {exc}", parent=self)
            return None

    def _handle_toggle_favorite(self, anime_id: int) -> Anime | None:
        try:
            updated = self._service.toggle_favorite(anime_id)
            self._refresh_all_views()
            return updated
        except Exception as exc:  # pragma: no cover - defensive UI guard
            messagebox.showerror("Update Error", f"Could not update favorite: {exc}", parent=self)
            return None
