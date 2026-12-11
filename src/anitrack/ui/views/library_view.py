"""Anime Library view with search, filtering, sorting, and responsive cover cards."""

from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from anitrack.models import Anime, AnimeStatus, MediaType, SortOption
from anitrack.service import AnimeService
from anitrack.ui.components.anime_card import AnimeCard
from anitrack.ui.components.empty_state import EmptyState
from anitrack.ui.theme import PALETTE, SmoothScrollableFrame, refresh_scroll_region


class LibraryView(ctk.CTkFrame):
    """Filterable, sortable anime library grid view."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        service: AnimeService,
        on_add_anime: Callable[[], None],
        on_edit_anime: Callable[[Anime], None],
        on_delete_anime: Callable[[Anime], None],
        on_details: Optional[Callable[[Anime], None]],
        on_increment_episode: Callable[[int, int], None],
        on_toggle_favorite: Callable[[int], None],
        on_open_discover: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self._service = service
        self._on_add_anime = on_add_anime
        self._on_edit_anime = on_edit_anime
        self._on_delete_anime = on_delete_anime
        self._on_details = on_details
        self._on_increment_episode = on_increment_episode
        self._on_toggle_favorite = on_toggle_favorite
        self._on_open_discover = on_open_discover

        self._entries: list[Anime] = []
        self._cards_by_id: dict[int, AnimeCard] = {}
        self._card_positions: dict[int, tuple[int, int, int]] = {}
        self._empty_state: Optional[EmptyState] = None
        self._empty_mode: Optional[str] = None
        self._last_genre_values: list[str] = ["All Genres"]
        self._current_cols = 0
        self._last_resize_width = 0
        self._resize_after_id: str | None = None
        self._search_after_id: str | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Top header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 12))
        header.grid_columnconfigure(0, weight=1)

        left_title = ctk.CTkFrame(header, fg_color="transparent")
        left_title.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            left_title,
            text="Library",
            font=ctk.CTkFont(size=26, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).pack(side="left")

        self._count_badge = ctk.CTkLabel(
            left_title,
            text="0 titles",
            fg_color=PALETTE["accent_soft"],
            text_color=PALETTE["accent_text"],
            corner_radius=10,
            padx=10,
            pady=3,
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self._count_badge.pack(side="left", padx=(12, 0))

        ctk.CTkButton(
            header,
            text="+ Add Entry",
            command=self._on_add_anime,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            height=38,
            width=128,
            corner_radius=10,
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=1, sticky="e")

        # Search & filter toolbar
        toolbar = ctk.CTkFrame(
            self,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        toolbar.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 14))
        for col in range(4):
            toolbar.grid_columnconfigure(col, weight=1)

        search_row = ctk.CTkFrame(toolbar, fg_color="transparent")
        search_row.grid(row=0, column=0, columnspan=4, sticky="ew", padx=12, pady=(12, 8))
        search_row.grid_columnconfigure(0, weight=1)

        self._search_var = ctk.StringVar(value="")
        self._search_entry = ctk.CTkEntry(
            search_row,
            textvariable=self._search_var,
            placeholder_text="Search anime or manga by title, genre, or notes...",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        self._search_entry.bind("<KeyRelease>", self._on_search_key)

        self._favorites_var = ctk.BooleanVar(value=False)
        self._favorites_switch = ctk.CTkSwitch(
            search_row,
            text="Favorites Only",
            variable=self._favorites_var,
            command=self.refresh,
            progress_color=PALETTE["favorite_on"],
            button_color=PALETTE["text_primary"],
            text_color=PALETTE["text_secondary"],
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self._favorites_switch.grid(row=0, column=1, sticky="e")

        self._type_var = ctk.StringVar(value="All Types")
        self._type_menu = ctk.CTkOptionMenu(
            toolbar,
            values=["All Types", *MediaType.values()],
            variable=self._type_var,
            command=lambda _val: self.refresh(),
            height=34,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )
        self._type_menu.grid(row=1, column=0, sticky="ew", padx=(12, 6), pady=(0, 12))

        self._status_var = ctk.StringVar(value="All Statuses")
        self._status_menu = ctk.CTkOptionMenu(
            toolbar,
            values=["All Statuses", *AnimeStatus.values()],
            variable=self._status_var,
            command=lambda _val: self.refresh(),
            height=34,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )
        self._status_menu.grid(row=1, column=1, sticky="ew", padx=6, pady=(0, 12))

        self._genre_var = ctk.StringVar(value="All Genres")
        self._genre_menu = ctk.CTkOptionMenu(
            toolbar,
            values=["All Genres"],
            variable=self._genre_var,
            command=lambda _val: self.refresh(),
            height=34,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )
        self._genre_menu.grid(row=1, column=2, sticky="ew", padx=6, pady=(0, 12))

        self._sort_var = ctk.StringVar(value=SortOption.RECENTLY_UPDATED.value)
        self._sort_menu = ctk.CTkOptionMenu(
            toolbar,
            values=SortOption.values(),
            variable=self._sort_var,
            command=lambda _val: self.refresh(),
            height=34,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )
        self._sort_menu.grid(row=1, column=3, sticky="ew", padx=(6, 12), pady=(0, 12))

        # Scrollable cards area
        self._scroll_area = SmoothScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self._scroll_area.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 14))
        self._scroll_area.bind("<Configure>", self._on_resize, add=True)

        self.refresh()

    def set_status_filter(self, status: AnimeStatus) -> None:
        """Apply a specific status filter (e.g., when navigating from Dashboard)."""
        self._status_var.set(status.value)
        self.refresh()

    def clear_filters(self) -> None:
        """Reset all search, filter, and favorite controls to defaults."""
        self._search_var.set("")
        self._type_var.set("All Types")
        self._status_var.set("All Statuses")
        self._genre_var.set("All Genres")
        self._favorites_var.set(False)
        self._sort_var.set(SortOption.RECENTLY_UPDATED.value)
        self.refresh()

    def _on_search_key(self, _event: object) -> None:
        if self._search_after_id is not None:
            self.after_cancel(self._search_after_id)
        self._search_after_id = self.after(180, self.refresh)

    def _on_resize(self, event: object) -> None:
        width = getattr(event, "width", 0)
        if width <= 0 or width == self._last_resize_width:
            return
        self._last_resize_width = width
        if self._resize_after_id is not None:
            self.after_cancel(self._resize_after_id)
        self._resize_after_id = self.after(120, self._reflow_if_needed)

    def _compute_columns(self) -> int:
        scaling = ctk.ScalingTracker.get_widget_scaling(self)
        logical_width = max(self._scroll_area.winfo_width() / max(scaling, 0.5), 600)
        if logical_width >= 1220:
            return 3
        if logical_width >= 760:
            return 2
        return 1

    def _reflow_if_needed(self) -> None:
        self._resize_after_id = None
        cols = self._compute_columns()
        if cols != self._current_cols and self._entries:
            self._render_cards(cols)

    def _has_active_filters(self) -> bool:
        return bool(
            self._search_var.get().strip()
            or self._type_var.get() != "All Types"
            or self._status_var.get() != "All Statuses"
            or self._genre_var.get() != "All Genres"
            or self._favorites_var.get()
        )

    def refresh(self) -> None:
        """Reload genre options and filtered anime/manga cards from the service."""
        self._search_after_id = None

        genres = self._service.get_all_genres()
        genre_values = ["All Genres", *genres]
        if genre_values != self._last_genre_values:
            self._last_genre_values = genre_values
            self._genre_menu.configure(values=genre_values)
        if self._genre_var.get() not in genre_values:
            self._genre_var.set("All Genres")

        type_text = self._type_var.get()
        media_filter: Optional[MediaType] = (
            None if type_text == "All Types" else MediaType(type_text)
        )
        status_text = self._status_var.get()
        status_filter: Optional[AnimeStatus] = (
            None if status_text == "All Statuses" else AnimeStatus(status_text)
        )
        genre_text = self._genre_var.get()
        genre_filter = "" if genre_text == "All Genres" else genre_text
        sort_option = SortOption(self._sort_var.get())

        self._entries = self._service.list_anime(
            search_query=self._search_var.get(),
            media_type=media_filter,
            status=status_filter,
            genre=genre_filter,
            favorites_only=self._favorites_var.get(),
            sort_by=sort_option,
        )

        count = len(self._entries)
        self._count_badge.configure(text=f"{count} title" if count == 1 else f"{count} titles")
        self._render_cards(self._compute_columns())

    def _render_cards(self, cols: int) -> None:
        cols_changed = cols != self._current_cols
        self._current_cols = cols

        if not self._entries:
            for card in self._cards_by_id.values():
                card.destroy()
            self._cards_by_id.clear()
            self._card_positions.clear()

            is_db_empty = self._service.db.count_anime() == 0
            target_mode = "db_empty" if is_db_empty else ("filtered" if self._has_active_filters() else "no_filter_match")
            if self._empty_state is None or self._empty_mode != target_mode:
                if self._empty_state is not None:
                    self._empty_state.destroy()
                for col in range(3):
                    self._scroll_area.grid_columnconfigure(col, weight=0, uniform="")
                self._scroll_area.grid_columnconfigure(0, weight=1)
                self._empty_mode = target_mode
                if is_db_empty:
                    self._empty_state = EmptyState(
                        self._scroll_area,
                        title="No anime or manga in your library yet",
                        message="Add your first entry manually or browse airing, publishing, and released titles in Discover.",
                        primary_text="+ Add Entry",
                        on_primary=self._on_add_anime,
                        secondary_text="Browse Airing & Released",
                        on_secondary=self._on_open_discover,
                    )
                else:
                    self._empty_state = EmptyState(
                        self._scroll_area,
                        title="No matching entries found",
                        message="Try adjusting your search keywords, type, status filter, or favorite toggle.",
                        primary_text="Clear Filters" if self._has_active_filters() else "+ Add Entry",
                        on_primary=self.clear_filters if self._has_active_filters() else self._on_add_anime,
                    )
                self._empty_state.grid(row=0, column=0, sticky="ew", padx=6, pady=12)
            refresh_scroll_region(self._scroll_area, reset_top=True)
            return

        if self._empty_state is not None:
            self._empty_state.destroy()
            self._empty_state = None
            self._empty_mode = None

        if cols_changed or not self._cards_by_id:
            for col in range(3):
                self._scroll_area.grid_columnconfigure(col, weight=0, uniform="")
            for col in range(cols):
                self._scroll_area.grid_columnconfigure(col, weight=1, uniform="library_cards")

        desired_ids = {entry.id for entry in self._entries if entry.id is not None}
        for stale_id in [aid for aid in self._cards_by_id if aid not in desired_ids]:
            self._cards_by_id.pop(stale_id).destroy()
            self._card_positions.pop(stale_id, None)

        for idx, anime in enumerate(self._entries):
            if anime.id is None:
                continue
            row = idx // cols
            col = idx % cols
            pos_key = (cols, row, col)

            card = self._cards_by_id.get(anime.id)
            if card is None:
                card = AnimeCard(
                    self._scroll_area,
                    anime=anime,
                    on_increment=self._on_increment_episode,
                    on_toggle_favorite=self._on_toggle_favorite,
                    on_edit=self._on_edit_anime,
                    on_delete=self._on_delete_anime,
                    on_details=self._on_details,
                )
                self._cards_by_id[anime.id] = card
            else:
                card.update_anime(anime)

            if self._card_positions.get(anime.id) != pos_key:
                card.grid(row=row, column=col, sticky="ew", padx=6, pady=(0, 12))
                self._card_positions[anime.id] = pos_key

        refresh_scroll_region(self._scroll_area)
