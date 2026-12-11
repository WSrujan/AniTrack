"""Anime Library view with search, filtering, sorting, and responsive cover cards."""

from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from anitrack.models import Anime, AnimeStatus, MediaType, SortOption
from anitrack.service import AnimeService
from anitrack.ui.components.anime_card import AnimeCard
from anitrack.ui.components.empty_state import EmptyState
from anitrack.ui.theme import PALETTE, STATUS_COLORS, SmoothScrollableFrame, get_font, refresh_scroll_region


class CompactLibraryRow(ctk.CTkFrame):
    """Single-line MAL-style table row for fast scanning of large libraries."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        anime: Anime,
        on_increment: Callable[[int, int], None],
        on_edit: Callable[[Anime], None],
        on_delete: Callable[[Anime], None],
        on_details: Optional[Callable[[Anime], None]] = None,
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=10,
        )
        self._anime = anime
        self._on_increment = on_increment
        self._on_edit = on_edit
        self._on_delete = on_delete
        self._on_details = on_details
        self._last_snapshot: Optional[tuple[object, ...]] = None

        self.grid_columnconfigure(1, weight=1)

        self._type_badge = ctk.CTkLabel(
            self,
            text="Anime",
            width=50,
            corner_radius=6,
            padx=5,
            pady=2,
            font=get_font(10, "bold"),
        )
        self._type_badge.grid(row=0, column=0, padx=(10, 8), pady=8)

        self._title_label = ctk.CTkLabel(
            self,
            text="",
            font=get_font(13, "bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
            cursor="hand2" if on_details else "",
        )
        self._title_label.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=8)
        if on_details is not None:
            self._title_label.bind("<Button-1>", lambda _e: on_details(self._anime))

        self._status_badge = ctk.CTkLabel(
            self,
            text="",
            width=82,
            text_color="#FFFFFF",
            corner_radius=6,
            padx=6,
            pady=2,
            font=get_font(11, "bold"),
        )
        self._status_badge.grid(row=0, column=2, padx=4, pady=8)

        self._rating_label = ctk.CTkLabel(
            self,
            text="",
            width=52,
            font=get_font(12),
            text_color=PALETTE["text_secondary"],
            anchor="e",
        )
        self._rating_label.grid(row=0, column=3, padx=4, pady=8)

        self._ep_label = ctk.CTkLabel(
            self,
            text="",
            width=96,
            font=get_font(12, "bold"),
            text_color=PALETTE["text_primary"],
            anchor="e",
        )
        self._ep_label.grid(row=0, column=4, padx=(4, 6), pady=8)

        self._dec_btn = ctk.CTkButton(
            self,
            text="−1",
            width=28,
            height=26,
            corner_radius=6,
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            font=get_font(11, "bold"),
            command=lambda: self._step(-1),
        )
        self._dec_btn.grid(row=0, column=5, padx=2, pady=8)

        self._inc_btn = ctk.CTkButton(
            self,
            text="+1",
            width=28,
            height=26,
            corner_radius=6,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            font=get_font(11, "bold"),
            command=lambda: self._step(1),
        )
        self._inc_btn.grid(row=0, column=6, padx=2, pady=8)

        ctk.CTkButton(
            self,
            text="Edit",
            width=42,
            height=26,
            corner_radius=6,
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            font=get_font(11),
            command=lambda: self._on_edit(self._anime),
        ).grid(row=0, column=7, padx=(4, 2), pady=8)

        ctk.CTkButton(
            self,
            text="Del",
            width=36,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=PALETTE["danger_soft"],
            text_color=PALETTE["danger"],
            border_width=1,
            border_color=PALETTE["danger"],
            font=get_font(11),
            command=lambda: self._on_delete(self._anime),
        ).grid(row=0, column=8, padx=(2, 10), pady=8)

        self.update_anime(anime)

    def _step(self, delta: int) -> None:
        if self._anime.id is not None:
            self._on_increment(self._anime.id, delta)

    def update_anime(self, anime: Anime) -> None:
        self._anime = anime
        snap = (
            anime.title,
            anime.media_type,
            anime.status,
            anime.personal_rating,
            anime.watched_episodes,
            anime.total_episodes,
            anime.is_favorite,
        )
        if snap == self._last_snapshot:
            return
        self._last_snapshot = snap

        if anime.media_type == MediaType.MANGA:
            self._type_badge.configure(
                text="Manga",
                fg_color=("#CCFBF1", "#134E4A"),
                text_color=("#0F766E", "#5EEAD4"),
            )
        else:
            self._type_badge.configure(
                text="Anime",
                fg_color=PALETTE["accent_soft"],
                text_color=PALETTE["accent_text"],
            )

        fav_prefix = "♥ " if anime.is_favorite else ""
        title_txt = anime.title if len(anime.title) <= 48 else anime.title[:45].rstrip() + "..."
        self._title_label.configure(text=f"{fav_prefix}{title_txt}")
        self._status_badge.configure(text=anime.status.value, fg_color=STATUS_COLORS[anime.status])
        self._rating_label.configure(
            text=f"★ {anime.personal_rating:.1f}" if anime.personal_rating is not None else "—"
        )
        self._ep_label.configure(text=anime.episodes_display)

        can_dec = anime.id is not None and anime.watched_episodes > 0
        can_inc = anime.id is not None and (
            anime.total_episodes is None or anime.watched_episodes < anime.total_episodes
        )
        self._dec_btn.configure(state="normal" if can_dec else "disabled")
        self._inc_btn.configure(state="normal" if can_inc else "disabled")


class LibraryView(ctk.CTkFrame):
    """Filterable, sortable anime & manga library with Grid/Compact modes and MAL Import/Export."""

    BATCH_SIZE = 30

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
        on_import_library: Optional[Callable[[], None]] = None,
        on_export_library: Optional[Callable[[], None]] = None,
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
        self._on_import_library = on_import_library
        self._on_export_library = on_export_library

        self._entries: list[Anime] = []
        self._visible_limit = self.BATCH_SIZE
        self._cards_by_id: dict[int, AnimeCard | CompactLibraryRow] = {}
        self._card_positions: dict[int, tuple[object, ...]] = {}
        self._rendered_compact_mode = False
        self._load_more_btn: Optional[ctk.CTkButton] = None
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

        header_actions = ctk.CTkFrame(header, fg_color="transparent")
        header_actions.grid(row=0, column=1, sticky="e")

        if self._on_import_library is not None:
            ctk.CTkButton(
                header_actions,
                text="Import MAL/JSON",
                command=self._on_import_library,
                fg_color=PALETTE["bg_card"],
                hover_color=PALETTE["nav_hover"],
                text_color=PALETTE["text_primary"],
                border_width=1,
                border_color=PALETTE["border"],
                height=36,
                corner_radius=10,
                font=get_font(12, "bold"),
            ).pack(side="left", padx=(0, 6))

        if self._on_export_library is not None:
            ctk.CTkButton(
                header_actions,
                text="Export",
                command=self._on_export_library,
                fg_color=PALETTE["bg_card"],
                hover_color=PALETTE["nav_hover"],
                text_color=PALETTE["text_primary"],
                border_width=1,
                border_color=PALETTE["border"],
                height=36,
                width=74,
                corner_radius=10,
                font=get_font(12, "bold"),
            ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            header_actions,
            text="+ Add Entry",
            command=self._on_add_anime,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            height=36,
            width=118,
            corner_radius=10,
            font=get_font(13, "bold"),
        ).pack(side="left")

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
            placeholder_text="Search anime or manga by title, genre, or notes... (Ctrl+F)",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._search_entry.bind("<KeyRelease>", self._on_search_key)

        self._reset_btn = ctk.CTkButton(
            search_row,
            text="Reset",
            width=64,
            height=32,
            corner_radius=8,
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_secondary"],
            border_width=1,
            border_color=PALETTE["border"],
            font=get_font(11, "bold"),
            command=self.clear_filters,
        )

        self._view_mode_var = ctk.StringVar(value="Cards")
        self._view_mode_seg = ctk.CTkSegmentedButton(
            search_row,
            values=["Cards", "Compact"],
            variable=self._view_mode_var,
            command=lambda _val: self.refresh(),
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["bg_input"],
            unselected_hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            height=32,
        )
        self._view_mode_seg.grid(row=0, column=2, padx=(0, 12))

        self._favorites_var = ctk.BooleanVar(value=False)
        self._favorites_switch = ctk.CTkSwitch(
            search_row,
            text="Favorites Only",
            variable=self._favorites_var,
            command=self.refresh,
            progress_color=PALETTE["favorite_on"],
            button_color=PALETTE["text_primary"],
            text_color=PALETTE["text_secondary"],
            font=get_font(12, "bold"),
        )
        self._favorites_switch.grid(row=0, column=3, sticky="e")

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

        # Scrollable cards area (auto-loads next batch on scroll)
        self._scroll_area = SmoothScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            on_scroll_near_end=self._maybe_load_more,
        )
        self._scroll_area.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 14))
        self._scroll_area.bind("<Configure>", self._on_resize, add=True)

        self.refresh()

    def _maybe_load_more(self) -> None:
        if self._visible_limit < len(self._entries):
            self._show_more()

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
        if width <= 0 or abs(width - self._last_resize_width) < 12:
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
        if self._has_active_filters():
            self._reset_btn.grid(row=0, column=1, padx=(0, 10))
        else:
            self._reset_btn.grid_remove()
        self._render_cards(self._compute_columns())

    def _show_more(self) -> None:
        self._visible_limit += self.BATCH_SIZE
        self._render_cards(self._compute_columns())

    def _render_cards(self, cols: int) -> None:
        is_compact = self._view_mode_var.get() == "Compact"
        effective_cols = 1 if is_compact else cols
        cols_changed = effective_cols != self._current_cols
        mode_changed = is_compact != self._rendered_compact_mode
        self._current_cols = effective_cols

        if mode_changed:
            for card in self._cards_by_id.values():
                card.destroy()
            self._cards_by_id.clear()
            self._card_positions.clear()
            self._rendered_compact_mode = is_compact

        if self._load_more_btn is not None:
            self._load_more_btn.destroy()
            self._load_more_btn = None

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
                        message="Add your first entry manually, import from MyAnimeList XML, or browse Discover.",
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

        if cols_changed or mode_changed or not self._cards_by_id:
            for col in range(3):
                self._scroll_area.grid_columnconfigure(col, weight=0, uniform="")
            if is_compact:
                self._scroll_area.grid_columnconfigure(0, weight=1)
            else:
                for col in range(effective_cols):
                    self._scroll_area.grid_columnconfigure(col, weight=1, uniform="library_cards")

        visible_entries = self._entries[: self._visible_limit]
        desired_ids = {entry.id for entry in visible_entries if entry.id is not None}
        for stale_id in [aid for aid in self._cards_by_id if aid not in desired_ids]:
            self._cards_by_id.pop(stale_id).destroy()
            self._card_positions.pop(stale_id, None)

        for idx, anime in enumerate(visible_entries):
            if anime.id is None:
                continue
            row = idx if is_compact else (idx // effective_cols)
            col = 0 if is_compact else (idx % effective_cols)
            pos_key = (is_compact, effective_cols, row, col)

            card = self._cards_by_id.get(anime.id)
            if card is None:
                if is_compact:
                    card = CompactLibraryRow(
                        self._scroll_area,
                        anime=anime,
                        on_increment=self._on_increment_episode,
                        on_edit=self._on_edit_anime,
                        on_delete=self._on_delete_anime,
                        on_details=self._on_details,
                    )
                else:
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
                pady = (0, 6) if is_compact else (0, 12)
                card.grid(row=row, column=col, sticky="ew", padx=6, pady=pady)
                self._card_positions[anime.id] = pos_key

        remaining = len(self._entries) - len(visible_entries)
        if remaining > 0:
            next_row = len(visible_entries) if is_compact else ((len(visible_entries) - 1) // effective_cols + 1)
            self._load_more_btn = ctk.CTkButton(
                self._scroll_area,
                text=f"Load More ({remaining} remaining)",
                command=self._show_more,
                height=36,
                corner_radius=10,
                fg_color=PALETTE["bg_card"],
                hover_color=PALETTE["nav_hover"],
                text_color=PALETTE["accent_text"],
                border_width=1,
                border_color=PALETTE["border"],
                font=get_font(12, "bold"),
            )
            self._load_more_btn.grid(row=next_row, column=0, columnspan=effective_cols, pady=(4, 14))

        refresh_scroll_region(self._scroll_area)
