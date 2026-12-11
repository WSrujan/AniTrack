"""Anime cover card widget displaying poster, metadata, progress bar, and quick actions."""

from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from anitrack.models import Anime, MediaType
from anitrack.ui.theme import PALETTE, STATUS_COLORS, get_font, load_cover_ctk_image


class AnimeCard(ctk.CTkFrame):
    """Card widget representing a single anime entry with flicker-free in-place updates."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        anime: Anime,
        on_increment: Callable[[int, int], None],
        on_toggle_favorite: Callable[[int], None],
        on_edit: Callable[[Anime], None],
        on_delete: Callable[[Anime], None],
        on_details: Optional[Callable[[Anime], None]] = None,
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
        self._on_increment = on_increment
        self._on_toggle_favorite = on_toggle_favorite
        self._on_edit = on_edit
        self._on_delete = on_delete
        self._on_details = on_details
        self._cover_size = (84, 120) if compact else (96, 136)
        self._cover_key: Optional[tuple[str, str]] = None
        self._last_snapshot: Optional[tuple[object, ...]] = None
        self._last_wrap_width = 0

        self.grid_columnconfigure(1, weight=1, minsize=212)

        self._cover_label = ctk.CTkLabel(
            self,
            text="",
            cursor="hand2" if on_details else "",
        )
        self._cover_label.grid(row=0, column=0, rowspan=5, sticky="n", padx=(12, 10), pady=12)
        if on_details is not None:
            self._cover_label.bind("<Button-1>", lambda _e: self._open_details())

        # Header row: Title + Favorite button
        header_row = ctk.CTkFrame(self, fg_color="transparent")
        header_row.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=(12, 2))
        header_row.grid_columnconfigure(0, weight=1)

        self._title_label = ctk.CTkLabel(
            header_row,
            text="",
            font=get_font(15, "bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
            wraplength=180,
            justify="left",
            cursor="hand2" if on_details else "",
        )
        self._title_label.grid(row=0, column=0, sticky="w")
        if on_details is not None:
            self._title_label.bind("<Button-1>", lambda _e: self._open_details())

        self._fav_btn = ctk.CTkButton(
            header_row,
            text="♡",
            width=28,
            height=28,
            corner_radius=8,
            fg_color="transparent",
            hover_color=PALETTE["bg_card_alt"],
            text_color=PALETTE["favorite_off"],
            font=get_font(17, "bold"),
            command=self._handle_favorite_click,
        )
        self._fav_btn.grid(row=0, column=1, sticky="ne", padx=(4, 0))

        # Type badge + Status badge + Ongoing badge + Year/Rating row
        meta_row = ctk.CTkFrame(self, fg_color="transparent")
        meta_row.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=(2, 4))

        self._type_badge = ctk.CTkLabel(
            meta_row,
            text="Anime",
            corner_radius=6,
            padx=6,
            pady=2,
            font=get_font(10, "bold"),
        )
        self._type_badge.pack(side="left", padx=(0, 5))

        self._status_badge = ctk.CTkLabel(
            meta_row,
            text="",
            text_color="#FFFFFF",
            corner_radius=6,
            padx=7,
            pady=2,
            font=get_font(11, "bold"),
        )
        self._status_badge.pack(side="left")

        self._ongoing_badge = ctk.CTkLabel(
            meta_row,
            text="Ongoing",
            fg_color=PALETTE["accent_soft"],
            text_color=PALETTE["accent_text"],
            corner_radius=6,
            padx=6,
            pady=2,
            font=get_font(11, "bold"),
        )

        self._meta_label = ctk.CTkLabel(
            meta_row,
            text="",
            font=get_font(11),
            text_color=PALETTE["text_secondary"],
            anchor="w",
        )
        self._meta_label.pack(side="left", padx=(6, 0))

        # Genre line
        self._genre_label = ctk.CTkLabel(
            self,
            text="",
            font=get_font(12),
            text_color=PALETTE["text_muted"],
            anchor="w",
            justify="left",
            wraplength=180,
        )
        self._genre_label.grid(row=2, column=1, sticky="ew", padx=(0, 12), pady=(0, 4))

        # Progress bar & episode count
        progress_frame = ctk.CTkFrame(self, fg_color="transparent")
        progress_frame.grid(row=3, column=1, sticky="ew", padx=(0, 12), pady=(2, 4))
        progress_frame.grid_columnconfigure(0, weight=1)

        self._ep_label = ctk.CTkLabel(
            progress_frame,
            text="",
            font=get_font(12, "bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        )
        self._ep_label.grid(row=0, column=0, sticky="w")

        self._pct_label = ctk.CTkLabel(
            progress_frame,
            text="",
            font=get_font(11),
            text_color=PALETTE["accent_text"],
            anchor="e",
        )
        self._pct_label.grid(row=0, column=1, sticky="e")

        self._progress_bar = ctk.CTkProgressBar(
            progress_frame,
            height=8,
            corner_radius=4,
            fg_color=PALETTE["progress_track"],
        )
        self._progress_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        # Quick action controls row (sized to fit comfortably without clipping)
        actions_row = ctk.CTkFrame(self, fg_color="transparent")
        actions_row.grid(row=4, column=1, sticky="ew", padx=(0, 12), pady=(4, 12))
        actions_row.grid_columnconfigure(2, weight=1)

        self._dec_btn = ctk.CTkButton(
            actions_row,
            text="−1",
            width=28,
            height=28,
            corner_radius=8,
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            font=get_font(12, "bold"),
            command=lambda: self._handle_increment(-1),
        )
        self._dec_btn.grid(row=0, column=0, padx=(0, 3))

        self._inc_btn = ctk.CTkButton(
            actions_row,
            text="+1",
            width=28,
            height=28,
            corner_radius=8,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            font=get_font(12, "bold"),
            command=lambda: self._handle_increment(1),
        )
        self._inc_btn.grid(row=0, column=1)

        if self._on_details is not None:
            self._info_btn = ctk.CTkButton(
                actions_row,
                text="Info",
                width=40,
                height=28,
                corner_radius=8,
                fg_color=PALETTE["accent_soft"],
                hover_color=PALETTE["nav_hover"],
                text_color=PALETTE["accent_text"],
                font=get_font(11, "bold"),
                command=self._open_details,
            )
            self._info_btn.grid(row=0, column=3, padx=(4, 4))

        self._edit_btn = ctk.CTkButton(
            actions_row,
            text="Edit",
            width=42,
            height=28,
            corner_radius=8,
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            font=get_font(11),
            command=lambda: self._on_edit(self._anime),
        )
        self._edit_btn.grid(row=0, column=4, padx=(0, 4))

        self._delete_btn = ctk.CTkButton(
            actions_row,
            text="Delete",
            width=48,
            height=28,
            corner_radius=8,
            fg_color="transparent",
            hover_color=PALETTE["danger_soft"],
            text_color=PALETTE["danger"],
            border_width=1,
            border_color=PALETTE["danger"],
            font=get_font(11),
            command=lambda: self._on_delete(self._anime),
        )
        self._delete_btn.grid(row=0, column=5)

        self.bind("<Configure>", self._on_card_configure)
        self.update_anime(anime)

    def _open_details(self) -> None:
        if self._on_details is not None:
            self._on_details(self._anime)

    def _on_card_configure(self, event: object) -> None:
        width = getattr(event, "width", 0)
        if width <= 0:
            return
        scaling = ctk.ScalingTracker.get_widget_scaling(self)
        logical_card_w = width / max(scaling, 0.5)
        logical_right_w = max(130, int(logical_card_w - self._cover_size[0] - 80))
        if abs(logical_right_w - self._last_wrap_width) >= 6:
            self._last_wrap_width = logical_right_w
            self._title_label.configure(wraplength=logical_right_w)
            self._genre_label.configure(wraplength=logical_right_w + 26)

    def _handle_favorite_click(self) -> None:
        if self._anime.id is not None:
            self._on_toggle_favorite(self._anime.id)

    def _handle_increment(self, delta: int) -> None:
        if self._anime.id is not None:
            self._on_increment(self._anime.id, delta)

    def update_anime(self, anime: Anime) -> None:
        """Update only changed card widgets in place without redundant canvas redraws."""
        self._anime = anime

        snapshot = (
            anime.title,
            anime.media_type,
            anime.status,
            anime.is_favorite,
            anime.release_year,
            anime.personal_rating,
            anime.is_ongoing,
            anime.genre,
            anime.watched_episodes,
            anime.total_episodes,
            anime.rewatch_count,
            anime.cover_image,
        )
        if snapshot == self._last_snapshot:
            return
        prev = self._last_snapshot
        self._last_snapshot = snapshot

        new_cover_key = (anime.cover_image, anime.title)
        if new_cover_key != self._cover_key:
            self._cover_key = new_cover_key
            cover_image = load_cover_ctk_image(anime.cover_image, anime.title, size=self._cover_size)
            self._cover_label.configure(image=cover_image)

        if prev is None or prev[0] != anime.title:
            display_title = anime.title if len(anime.title) <= 46 else anime.title[:43].rstrip() + "..."
            self._title_label.configure(text=display_title)

        if prev is None or prev[3] != anime.is_favorite:
            fav_text = "♥" if anime.is_favorite else "♡"
            fav_color = PALETTE["favorite_on"] if anime.is_favorite else PALETTE["favorite_off"]
            self._fav_btn.configure(text=fav_text, text_color=fav_color)

        status_color = STATUS_COLORS[anime.status]
        if prev is None or prev[2] != anime.status:
            self._status_badge.configure(text=anime.status.value, fg_color=status_color)

        if prev is None or prev[1] != anime.media_type:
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

        if prev is None or prev[4:7] != snapshot[4:7] or prev[10] != anime.rewatch_count:
            self._meta_label.pack_forget()
            self._ongoing_badge.pack_forget()
            meta_parts: list[str] = []
            if anime.release_year is not None:
                meta_parts.append(str(anime.release_year))
            if anime.personal_rating is not None:
                meta_parts.append(f"★ {anime.personal_rating:.1f}")
            elif not anime.is_ongoing:
                meta_parts.append("Unrated")
            if anime.rewatch_count > 0:
                meta_parts.append(f"↺{anime.rewatch_count}")
            self._meta_label.configure(text=" • ".join(meta_parts))
            if meta_parts:
                self._meta_label.pack(side="left", padx=(6, 0))

        if prev is None or prev[7] != anime.genre:
            genre_text = anime.genre if anime.genre else "No genres tagged"
            if len(genre_text) > 36:
                genre_text = genre_text[:33].rstrip() + "..."
            self._genre_label.configure(text=genre_text)

        if prev is None or prev[8:10] != snapshot[8:10] or prev[2] != anime.status:
            pct_label = f"{anime.progress_percent}%" if anime.progress_percent is not None else "Ongoing"
            self._ep_label.configure(text=anime.episodes_display)
            self._pct_label.configure(text=pct_label)
            self._progress_bar.configure(
                progress_color=status_color if anime.progress_ratio is not None else PALETTE["accent"]
            )
            if anime.progress_ratio is not None:
                self._progress_bar.set(anime.progress_ratio)
            else:
                ongoing_fill = 0.25 if anime.watched_episodes == 0 else min(0.85, 0.3 + (anime.watched_episodes % 12) * 0.05)
                self._progress_bar.set(ongoing_fill)

            can_dec = anime.id is not None and anime.watched_episodes > 0
            can_inc = anime.id is not None and (
                anime.total_episodes is None or anime.watched_episodes < anime.total_episodes
            )
            self._dec_btn.configure(state="normal" if can_dec else "disabled")
            self._inc_btn.configure(state="normal" if can_inc else "disabled")
