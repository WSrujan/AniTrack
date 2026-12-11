"""Anime cover card widget displaying poster, metadata, progress bar, and quick actions."""

from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from anitrack.models import Anime
from anitrack.ui.theme import PALETTE, STATUS_COLORS, load_cover_ctk_image


class AnimeCard(ctk.CTkFrame):
    """Card widget representing a single anime entry in the Library or Dashboard."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        anime: Anime,
        on_increment: Callable[[int, int], None],
        on_toggle_favorite: Callable[[int], None],
        on_edit: Callable[[Anime], None],
        on_delete: Callable[[Anime], None],
        compact: bool = False,
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        self._anime = anime
        self.grid_columnconfigure(1, weight=1)

        cover_size = (88, 124) if compact else (104, 148)
        cover_image = load_cover_ctk_image(anime.cover_image, anime.title, size=cover_size)

        cover_label = ctk.CTkLabel(
            self,
            text="",
            image=cover_image,
            corner_radius=10,
        )
        cover_label.grid(row=0, column=0, rowspan=5, sticky="n", padx=(12, 12), pady=12)

        # Right content column
        header_row = ctk.CTkFrame(self, fg_color="transparent")
        header_row.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=(12, 2))
        header_row.grid_columnconfigure(0, weight=1)

        display_title = anime.title if len(anime.title) <= 48 else anime.title[:45].rstrip() + "..."
        ctk.CTkLabel(
            header_row,
            text=display_title,
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
            wraplength=220,
            justify="left",
        ).grid(row=0, column=0, sticky="w")

        fav_text = "♥" if anime.is_favorite else "♡"
        fav_color = PALETTE["favorite_on"] if anime.is_favorite else PALETTE["favorite_off"]
        if anime.id is not None:
            anime_id = anime.id
            ctk.CTkButton(
                header_row,
                text=fav_text,
                width=30,
                height=28,
                corner_radius=8,
                fg_color="transparent",
                hover_color=PALETTE["bg_card_alt"],
                text_color=fav_color,
                font=ctk.CTkFont(size=17, weight="bold"),
                command=lambda: on_toggle_favorite(anime_id),
            ).grid(row=0, column=1, sticky="e", padx=(4, 0))

        # Status badge + Year + Rating row
        meta_row = ctk.CTkFrame(self, fg_color="transparent")
        meta_row.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=(2, 4))

        status_color = STATUS_COLORS[anime.status]
        ctk.CTkLabel(
            meta_row,
            text=anime.status.value,
            fg_color=status_color,
            text_color="#FFFFFF",
            corner_radius=6,
            padx=8,
            pady=2,
            font=ctk.CTkFont(size=11, weight="bold"),
        ).pack(side="left")

        if anime.is_ongoing:
            ctk.CTkLabel(
                meta_row,
                text="Ongoing",
                fg_color=PALETTE["accent_soft"],
                text_color=PALETTE["accent_text"],
                corner_radius=6,
                padx=7,
                pady=2,
                font=ctk.CTkFont(size=11, weight="bold"),
            ).pack(side="left", padx=(6, 0))

        meta_parts: list[str] = []
        if anime.release_year is not None:
            meta_parts.append(str(anime.release_year))
        if anime.personal_rating is not None:
            meta_parts.append(f"★ {anime.personal_rating:.1f}")
        else:
            meta_parts.append("Unrated")

        ctk.CTkLabel(
            meta_row,
            text="  •  ".join(meta_parts),
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text_secondary"],
        ).pack(side="left", padx=(8, 0))

        # Genre line
        genre_text = anime.genre if anime.genre else "No genres tagged"
        if len(genre_text) > 42:
            genre_text = genre_text[:39].rstrip() + "..."
        ctk.CTkLabel(
            self,
            text=genre_text,
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=2, column=1, sticky="ew", padx=(0, 12), pady=(0, 4))

        # Progress bar & episode count
        progress_frame = ctk.CTkFrame(self, fg_color="transparent")
        progress_frame.grid(row=3, column=1, sticky="ew", padx=(0, 12), pady=(2, 4))
        progress_frame.grid_columnconfigure(0, weight=1)

        pct_label = f"{anime.progress_percent}%" if anime.progress_percent is not None else "Ongoing"
        ctk.CTkLabel(
            progress_frame,
            text=anime.episodes_display,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            progress_frame,
            text=pct_label,
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["accent_text"],
            anchor="e",
        ).grid(row=0, column=1, sticky="e")

        progress_bar = ctk.CTkProgressBar(
            progress_frame,
            height=8,
            corner_radius=4,
            fg_color=PALETTE["progress_track"],
            progress_color=status_color if anime.progress_ratio is not None else PALETTE["accent"],
        )
        progress_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        if anime.progress_ratio is not None:
            progress_bar.set(anime.progress_ratio)
        else:
            # Show a subtle ongoing indicator scaled smoothly without claiming completion.
            ongoing_fill = 0.25 if anime.watched_episodes == 0 else min(0.85, 0.3 + (anime.watched_episodes % 12) * 0.05)
            progress_bar.set(ongoing_fill)

        # Quick action controls row
        actions_row = ctk.CTkFrame(self, fg_color="transparent")
        actions_row.grid(row=4, column=1, sticky="ew", padx=(0, 12), pady=(4, 12))
        actions_row.grid_columnconfigure(2, weight=1)

        if anime.id is not None:
            anime_id = anime.id
            can_dec = anime.watched_episodes > 0
            can_inc = anime.total_episodes is None or anime.watched_episodes < anime.total_episodes

            ctk.CTkButton(
                actions_row,
                text="−1",
                width=36,
                height=28,
                corner_radius=8,
                state="normal" if can_dec else "disabled",
                fg_color=PALETTE["bg_card_alt"],
                hover_color=PALETTE["nav_hover"],
                text_color=PALETTE["text_primary"],
                border_width=1,
                border_color=PALETTE["border"],
                font=ctk.CTkFont(size=12, weight="bold"),
                command=lambda: on_increment(anime_id, -1),
            ).grid(row=0, column=0, padx=(0, 6))

            ctk.CTkButton(
                actions_row,
                text="+1",
                width=36,
                height=28,
                corner_radius=8,
                state="normal" if can_inc else "disabled",
                fg_color=PALETTE["accent"],
                hover_color=PALETTE["accent_hover"],
                font=ctk.CTkFont(size=12, weight="bold"),
                command=lambda: on_increment(anime_id, 1),
            ).grid(row=0, column=1)

        ctk.CTkButton(
            actions_row,
            text="Edit",
            width=54,
            height=28,
            corner_radius=8,
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            font=ctk.CTkFont(size=12),
            command=lambda: on_edit(anime),
        ).grid(row=0, column=3, padx=(6, 6))

        ctk.CTkButton(
            actions_row,
            text="Delete",
            width=60,
            height=28,
            corner_radius=8,
            fg_color="transparent",
            hover_color=PALETTE["danger_soft"],
            text_color=PALETTE["danger"],
            border_width=1,
            border_color=PALETTE["danger"],
            font=ctk.CTkFont(size=12),
            command=lambda: on_delete(anime),
        ).grid(row=0, column=4)
