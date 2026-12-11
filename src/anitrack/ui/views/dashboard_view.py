"""Dashboard view showing library counts, status breakdown, and recently updated anime."""

from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from anitrack.models import Anime, AnimeStatus
from anitrack.service import AnimeService
from anitrack.ui.components.anime_card import AnimeCard
from anitrack.ui.components.empty_state import EmptyState
from anitrack.ui.components.stat_card import StatCard
from anitrack.ui.theme import PALETTE, STATUS_COLORS, SmoothScrollableFrame, refresh_scroll_region


class DashboardView(SmoothScrollableFrame):
    """Overview screen with library KPIs, status counts, and recently updated anime."""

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
        on_open_status: Callable[[AnimeStatus], None],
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
        self._on_open_status = on_open_status
        self._on_open_discover = on_open_discover

        self._recent_entries: list[Anime] = []
        self._cards_by_id: dict[int, AnimeCard] = {}
        self._card_positions: dict[int, tuple[int, int, int, tuple[int, int] | int]] = {}
        self._empty_state: Optional[EmptyState] = None
        self._current_cols = 0
        self._last_resize_width = 0
        self._resize_after_id: str | None = None

        self.grid_columnconfigure(0, weight=1)

        # Header row
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 16))
        header.grid_columnconfigure(0, weight=1)

        title_block = ctk.CTkFrame(header, fg_color="transparent")
        title_block.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            title_block,
            text="Dashboard",
            font=ctk.CTkFont(size=26, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_block,
            text="Your personal anime and manga library snapshot.",
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_secondary"],
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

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

        # Top Hero KPI row (Total Library, Episodes & Chapters, Favorites)
        hero_grid = ctk.CTkFrame(self, fg_color="transparent")
        hero_grid.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 14))
        for col in range(3):
            hero_grid.grid_columnconfigure(col, weight=1, uniform="hero_kpi")

        self._total_card = StatCard(
            hero_grid,
            title="TOTAL LIBRARY",
            value="0",
            subtitle="0 anime • 0 manga",
            accent_color=PALETTE["accent"],
        )
        self._total_card.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self._episodes_card = StatCard(
            hero_grid,
            title="EPISODES & CHAPTERS",
            value="0 eps",
            subtitle="0 chapters read",
            accent_color=("#6366F1", "#A855F7"),
        )
        self._episodes_card.grid(row=0, column=1, sticky="ew", padx=4)

        self._favorites_card = StatCard(
            hero_grid,
            title="FAVORITES",
            value="0",
            subtitle="Starred titles",
            accent_color=PALETTE["favorite_on"],
        )
        self._favorites_card.grid(row=0, column=2, sticky="ew", padx=(8, 0))

        # Status breakdown row (5 statuses)
        ctk.CTkLabel(
            self,
            text="Library by Status",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=2, column=0, sticky="ew", padx=24, pady=(6, 10))

        status_grid = ctk.CTkFrame(self, fg_color="transparent")
        status_grid.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 18))
        for col in range(5):
            status_grid.grid_columnconfigure(col, weight=1, uniform="status_kpi")

        self._status_cards: dict[AnimeStatus, StatCard] = {}
        for idx, status in enumerate(AnimeStatus):
            padx = (0, 6) if idx == 0 else ((6, 0) if idx == 4 else 4)
            card = StatCard(
                status_grid,
                title=status.value.upper(),
                value="0",
                subtitle="Click to filter",
                accent_color=STATUS_COLORS[status],
                on_click=lambda s=status: self._on_open_status(s),
            )
            card.grid(row=0, column=idx, sticky="ew", padx=padx)
            self._status_cards[status] = card

        # Recently Updated section
        ctk.CTkLabel(
            self,
            text="Recently Updated",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=4, column=0, sticky="ew", padx=24, pady=(4, 10))

        self._recent_container = ctk.CTkFrame(self, fg_color="transparent")
        self._recent_container.grid(row=5, column=0, sticky="ew", padx=24, pady=(0, 24))

        self.bind("<Configure>", self._on_resize, add=True)
        self.refresh()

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
        logical_width = max(self.winfo_width() / max(scaling, 0.5), 600)
        return 2 if logical_width >= 820 else 1

    def _reflow_if_needed(self) -> None:
        self._resize_after_id = None
        cols = self._compute_columns()
        if cols != self._current_cols and self._recent_entries:
            self._render_recent_cards(cols)

    def refresh(self) -> None:
        """Reload dashboard metrics and recently updated anime from the service."""
        summary = self._service.get_dashboard_summary(recent_limit=6)

        self._total_card.update_data(
            value=str(summary.total_anime),
            subtitle=f"{summary.anime_count} anime • {summary.manga_count} manga",
        )
        self._episodes_card.update_data(
            value=f"{summary.total_episodes_watched:,} eps",
            subtitle=f"{summary.total_chapters_read:,} chapters read",
        )
        self._favorites_card.update_data(value=str(summary.favorites_count))

        status_map = {
            AnimeStatus.WATCHING: summary.watching_count,
            AnimeStatus.COMPLETED: summary.completed_count,
            AnimeStatus.PLANNED: summary.planned_count,
            AnimeStatus.ON_HOLD: summary.on_hold_count,
            AnimeStatus.DROPPED: summary.dropped_count,
        }
        for status, count in status_map.items():
            self._status_cards[status].update_data(value=str(count))

        self._recent_entries = summary.recently_updated
        self._render_recent_cards(self._compute_columns())

    def _render_recent_cards(self, cols: int) -> None:
        cols_changed = cols != self._current_cols
        self._current_cols = cols

        if not self._recent_entries:
            for card in self._cards_by_id.values():
                card.destroy()
            self._cards_by_id.clear()
            self._card_positions.clear()

            if self._empty_state is None:
                for col in range(3):
                    self._recent_container.grid_columnconfigure(col, weight=0, uniform="")
                self._recent_container.grid_columnconfigure(0, weight=1)
                self._empty_state = EmptyState(
                    self._recent_container,
                    title="Your library is empty",
                    message="Add an anime or manga manually, or browse airing and released titles in Discover.",
                    primary_text="+ Add First Entry",
                    on_primary=self._on_add_anime,
                    secondary_text="Browse Airing & Released",
                    on_secondary=self._on_open_discover,
                )
                self._empty_state.grid(row=0, column=0, sticky="ew")
            refresh_scroll_region(self, reset_top=True)
            return

        if self._empty_state is not None:
            self._empty_state.destroy()
            self._empty_state = None

        if cols_changed or not self._cards_by_id:
            for col in range(3):
                self._recent_container.grid_columnconfigure(col, weight=0, uniform="")
            for col in range(cols):
                self._recent_container.grid_columnconfigure(col, weight=1, uniform="recent_cards")

        desired_ids = {entry.id for entry in self._recent_entries if entry.id is not None}
        for stale_id in [aid for aid in self._cards_by_id if aid not in desired_ids]:
            self._cards_by_id.pop(stale_id).destroy()
            self._card_positions.pop(stale_id, None)

        for idx, anime in enumerate(self._recent_entries):
            if anime.id is None:
                continue
            row = idx // cols
            col = idx % cols
            padx: tuple[int, int] | int = (
                (0, 8) if cols > 1 and col == 0 else ((8, 0) if cols > 1 and col == cols - 1 else 0)
            )
            pos_key = (cols, row, col, padx)

            card = self._cards_by_id.get(anime.id)
            if card is None:
                card = AnimeCard(
                    self._recent_container,
                    anime=anime,
                    on_increment=self._on_increment_episode,
                    on_toggle_favorite=self._on_toggle_favorite,
                    on_edit=self._on_edit_anime,
                    on_delete=self._on_delete_anime,
                    on_details=self._on_details,
                    compact=True,
                )
                self._cards_by_id[anime.id] = card
            else:
                card.update_anime(anime)

            if self._card_positions.get(anime.id) != pos_key:
                card.grid(row=row, column=col, sticky="ew", padx=padx, pady=(0, 12))
                self._card_positions[anime.id] = pos_key

        refresh_scroll_region(self)
