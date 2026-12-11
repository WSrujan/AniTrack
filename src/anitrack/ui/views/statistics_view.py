"""Statistics view showing watch totals, average rating, favorite genres, and status breakdown."""

from __future__ import annotations

from typing import Optional

import customtkinter as ctk

from anitrack.models import AnimeStatus
from anitrack.service import AnimeService
from anitrack.ui.components.empty_state import EmptyState
from anitrack.ui.components.stat_card import StatCard
from anitrack.ui.theme import PALETTE, STATUS_COLORS, SmoothScrollableFrame, refresh_scroll_region


class StatisticsView(SmoothScrollableFrame):
    """Analytics dashboard for episodes watched, ratings, genres, and status ratios."""

    def __init__(self, master: ctk.CTkBaseClass, *, service: AnimeService) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self._service = service
        self._panel_cols = 2
        self._last_resize_width = 0
        self._resize_after_id: str | None = None
        self._status_widgets: dict[AnimeStatus, tuple[ctk.CTkLabel, ctk.CTkProgressBar]] = {}
        self._score_widgets: dict[int, tuple[ctk.CTkLabel, ctk.CTkProgressBar]] = {}
        self._rendered_genres_sig: Optional[tuple] = None

        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 16))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Statistics",
            font=ctk.CTkFont(size=26, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            header,
            text="Insights across your personal anime collection.",
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_secondary"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Top KPI Cards
        kpi_row = ctk.CTkFrame(self, fg_color="transparent")
        kpi_row.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 16))
        for col in range(4):
            kpi_row.grid_columnconfigure(col, weight=1, uniform="stats_kpi")

        self._episodes_card = StatCard(
            kpi_row,
            title="EPISODES & CHAPTERS",
            value="0 eps",
            subtitle="0 chapters read",
            accent_color=PALETTE["accent"],
        )
        self._episodes_card.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self._avg_rating_card = StatCard(
            kpi_row,
            title="AVERAGE PERSONAL RATING",
            value="N/A",
            subtitle="No rated titles yet",
            accent_color=("#D97706", "#F59E0B"),
        )
        self._avg_rating_card.grid(row=0, column=1, sticky="ew", padx=4)

        self._library_size_card = StatCard(
            kpi_row,
            title="LIBRARY SIZE",
            value="0",
            subtitle="0 ongoing",
            accent_color=("#2563EB", "#3B82F6"),
        )
        self._library_size_card.grid(row=0, column=2, sticky="ew", padx=4)

        self._favorites_card = StatCard(
            kpi_row,
            title="FAVORITES",
            value="0",
            subtitle="Starred anime",
            accent_color=PALETTE["favorite_on"],
        )
        self._favorites_card.grid(row=0, column=3, sticky="ew", padx=(6, 0))

        # Two-column panels container
        self._panels_grid = ctk.CTkFrame(self, fg_color="transparent")
        self._panels_grid.grid(row=2, column=0, sticky="ew", padx=24, pady=(0, 24))
        self._panels_grid.grid_columnconfigure(0, weight=1, uniform="stats_panel")
        self._panels_grid.grid_columnconfigure(1, weight=1, uniform="stats_panel")

        self._status_panel = ctk.CTkFrame(
            self._panels_grid,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        self._status_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._status_panel.grid_columnconfigure(0, weight=1)

        self._genres_panel = ctk.CTkFrame(
            self._panels_grid,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        self._genres_panel.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self._genres_panel.grid_columnconfigure(0, weight=1)

        self._score_panel = ctk.CTkFrame(
            self,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        self._score_panel.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 24))
        self._score_panel.grid_columnconfigure(0, weight=1)

        self._init_status_panel()
        self._init_score_panel()
        self.bind("<Configure>", self._on_resize, add=True)
        self.refresh()

    def _init_status_panel(self) -> None:
        """Create the 5 fixed status breakdown rows once for flicker-free updates."""
        ctk.CTkLabel(
            self._status_panel,
            text="Breakdown by Watching Status",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 12))

        for idx, status in enumerate(AnimeStatus, start=1):
            row_frame = ctk.CTkFrame(self._status_panel, fg_color="transparent")
            row_frame.grid(row=idx, column=0, sticky="ew", padx=18, pady=(0, 12))
            row_frame.grid_columnconfigure(0, weight=1)

            top_line = ctk.CTkFrame(row_frame, fg_color="transparent")
            top_line.grid(row=0, column=0, sticky="ew")
            top_line.grid_columnconfigure(1, weight=1)

            ctk.CTkFrame(
                top_line,
                width=10,
                height=10,
                corner_radius=5,
                fg_color=STATUS_COLORS[status],
            ).grid(row=0, column=0, padx=(0, 8))

            ctk.CTkLabel(
                top_line,
                text=status.value,
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=PALETTE["text_primary"],
                anchor="w",
            ).grid(row=0, column=1, sticky="w")

            count_lbl = ctk.CTkLabel(
                top_line,
                text="0 (0.0%)",
                font=ctk.CTkFont(size=12),
                text_color=PALETTE["text_secondary"],
                anchor="e",
            )
            count_lbl.grid(row=0, column=2, sticky="e")

            bar = ctk.CTkProgressBar(
                row_frame,
                height=8,
                corner_radius=4,
                fg_color=PALETTE["progress_track"],
                progress_color=STATUS_COLORS[status],
            )
            bar.grid(row=1, column=0, sticky="ew", pady=(6, 0))
            bar.set(0.0)
            self._status_widgets[status] = (count_lbl, bar)

        ctk.CTkFrame(self._status_panel, height=8, fg_color="transparent").grid(row=10, column=0)

    def _init_score_panel(self) -> None:
        """Create fixed 10->1 score distribution rows once for flicker-free updates."""
        ctk.CTkLabel(
            self._score_panel,
            text="Score Distribution (10 → 1)",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 12))

        for idx, score in enumerate(range(10, 0, -1), start=1):
            row = ctk.CTkFrame(self._score_panel, fg_color="transparent")
            row.grid(row=idx, column=0, sticky="ew", padx=18, pady=(0, 8))
            row.grid_columnconfigure(1, weight=1)

            ctk.CTkLabel(
                row,
                text=f"★ {score:>2}",
                width=42,
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color=PALETTE["text_primary"],
                anchor="w",
            ).grid(row=0, column=0, padx=(0, 10))

            bar = ctk.CTkProgressBar(
                row,
                height=8,
                corner_radius=4,
                fg_color=PALETTE["progress_track"],
                progress_color=("#D97706", "#F59E0B") if score >= 8 else PALETTE["accent"],
            )
            bar.grid(row=0, column=1, sticky="ew")
            bar.set(0.0)

            count_lbl = ctk.CTkLabel(
                row,
                text="0",
                width=56,
                font=ctk.CTkFont(size=12),
                text_color=PALETTE["text_secondary"],
                anchor="e",
            )
            count_lbl.grid(row=0, column=2, padx=(10, 0))
            self._score_widgets[score] = (count_lbl, bar)

        ctk.CTkFrame(self._score_panel, height=8, fg_color="transparent").grid(row=12, column=0)

    def _on_resize(self, event: object) -> None:
        width = getattr(event, "width", 0)
        if width <= 0 or abs(width - self._last_resize_width) < 12:
            return
        self._last_resize_width = width
        if self._resize_after_id is not None:
            self.after_cancel(self._resize_after_id)
        self._resize_after_id = self.after(120, self._reflow_panels)

    def _reflow_panels(self) -> None:
        self._resize_after_id = None
        scaling = ctk.ScalingTracker.get_widget_scaling(self)
        logical_width = max(self.winfo_width() / max(scaling, 0.5), 600)
        target_cols = 2 if logical_width >= 760 else 1
        if target_cols == self._panel_cols:
            return
        self._panel_cols = target_cols
        if target_cols == 2:
            self._panels_grid.grid_columnconfigure(0, weight=1, uniform="stats_panel")
            self._panels_grid.grid_columnconfigure(1, weight=1, uniform="stats_panel")
            self._status_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=0)
            self._genres_panel.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=0)
        else:
            self._panels_grid.grid_columnconfigure(0, weight=1, uniform="")
            self._panels_grid.grid_columnconfigure(1, weight=0, uniform="")
            self._status_panel.grid(row=0, column=0, sticky="nsew", padx=0, pady=(0, 12))
            self._genres_panel.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)

    def refresh(self) -> None:
        """Recompute and re-render all statistics panels."""
        stats = self._service.get_statistics_summary(top_genres_limit=8)

        self._episodes_card.update_data(
            value=f"{stats.total_episodes_watched:,} eps",
            subtitle=f"{stats.estimated_watch_hours:,.1f} hrs watched • {stats.total_chapters_read:,} ch read",
        )
        if stats.average_rating is not None:
            self._avg_rating_card.update_data(
                value=f"{stats.average_rating:.2f} / 10",
                subtitle=f"{stats.rated_count} rated • {stats.completion_rate:.0f}% completed",
            )
        else:
            self._avg_rating_card.update_data(
                value="N/A",
                subtitle=f"{stats.completion_rate:.0f}% completed",
            )

        self._library_size_card.update_data(
            value=str(stats.total_anime),
            subtitle=f"{stats.anime_count} anime • {stats.manga_count} manga • {stats.total_rewatches} rewatches",
        )
        self._favorites_card.update_data(value=str(stats.favorites_count))

        self._render_status_panel(stats.status_breakdown)
        self._render_genres_panel(stats.favorite_genres)
        self._render_score_distribution(stats.score_distribution)
        refresh_scroll_region(self)

    def _render_score_distribution(self, distribution: list[tuple[int, int]]) -> None:
        max_count = max((count for _s, count in distribution), default=0) or 1
        for score, count in distribution:
            lbl, bar = self._score_widgets[score]
            lbl.configure(text=f"{count} title" if count == 1 else f"{count} titles")
            bar.set(count / max_count)

    def _render_status_panel(self, breakdown: list) -> None:
        for status, count, pct in breakdown:
            lbl, bar = self._status_widgets[status]
            lbl.configure(text=f"{count} ({pct:.1f}%)")
            bar.set(pct / 100.0)

    def _render_genres_panel(self, favorite_genres: list[tuple[str, int]]) -> None:
        sig = tuple(favorite_genres)
        if sig == self._rendered_genres_sig:
            return
        self._rendered_genres_sig = sig

        for child in self._genres_panel.winfo_children():
            child.destroy()

        ctk.CTkLabel(
            self._genres_panel,
            text="Favorite Genres",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 12))

        if not favorite_genres:
            EmptyState(
                self._genres_panel,
                title="No genre data yet",
                message="Tag genres on your anime entries to see your top genres here.",
            ).grid(row=1, column=0, sticky="ew", padx=18, pady=(4, 18))
            return

        max_count = max(count for _name, count in favorite_genres) or 1
        for idx, (genre_name, count) in enumerate(favorite_genres, start=1):
            row_frame = ctk.CTkFrame(self._genres_panel, fg_color="transparent")
            row_frame.grid(row=idx, column=0, sticky="ew", padx=18, pady=(0, 12))
            row_frame.grid_columnconfigure(0, weight=1)

            top_line = ctk.CTkFrame(row_frame, fg_color="transparent")
            top_line.grid(row=0, column=0, sticky="ew")
            top_line.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                top_line,
                text=f"{idx}. {genre_name}",
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=PALETTE["text_primary"],
                anchor="w",
            ).grid(row=0, column=0, sticky="w")

            label = "1 title" if count == 1 else f"{count} titles"
            ctk.CTkLabel(
                top_line,
                text=label,
                font=ctk.CTkFont(size=12),
                text_color=PALETTE["accent_text"],
                anchor="e",
            ).grid(row=0, column=1, sticky="e")

            bar = ctk.CTkProgressBar(
                row_frame,
                height=8,
                corner_radius=4,
                fg_color=PALETTE["progress_track"],
                progress_color=PALETTE["accent"],
            )
            bar.grid(row=1, column=0, sticky="ew", pady=(6, 0))
            bar.set(count / max_count)

        ctk.CTkFrame(self._genres_panel, height=8, fg_color="transparent").grid(row=20, column=0)
