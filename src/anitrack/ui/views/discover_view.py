"""Discover view for browsing currently airing and released anime online."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Callable, Optional

import customtkinter as ctk
from PIL import Image

from anitrack.catalog import (
    CATALOG_GENRES,
    AnimeCatalogClient,
    AnimeSeason,
    CatalogCategory,
    CatalogError,
    CatalogItem,
    CatalogSort,
    normalize_title_key,
)
from anitrack.models import AnimeStatus, MediaType
from anitrack.service import AnimeService
from anitrack.ui.components.dialogs import CatalogDetailDialog
from anitrack.ui.components.empty_state import EmptyState
from anitrack.ui.theme import (
    COVER_DOWNLOAD_POOL,
    PALETTE,
    STATUS_COLORS,
    MainThreadDispatcher,
    SmoothScrollableFrame,
    get_font,
    load_cover_ctk_image,
    refresh_scroll_region,
)

_REMOTE_THUMB_CACHE: dict[str, ctk.CTkImage] = {}


class CatalogCard(ctk.CTkFrame):
    """Card displaying a remote catalog anime with one-click library add/status buttons."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        item: CatalogItem,
        existing_status: Optional[AnimeStatus],
        catalog_client: AnimeCatalogClient,
        on_quick_add: Callable[[CatalogItem, AnimeStatus], None],
        on_show_details: Optional[Callable[[CatalogItem, Optional[ctk.CTkImage]], None]] = None,
        on_dismiss: Optional[Callable[[CatalogItem], None]] = None,
        dispatcher: Optional[MainThreadDispatcher] = None,
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        self._item = item
        self._client = catalog_client
        self._on_show_details = on_show_details
        self._on_dismiss = on_dismiss
        self._dispatcher = dispatcher
        self._cover_size = (92, 132)
        self._last_wrap_width = 0
        self._current_cover_image: Optional[ctk.CTkImage] = _REMOTE_THUMB_CACHE.get(item.cover_url)
        self.grid_columnconfigure(1, weight=1, minsize=210)

        initial_cover = self._current_cover_image or load_cover_ctk_image(
            "", item.title, size=self._cover_size
        )
        self._cover_label = ctk.CTkLabel(
            self,
            text="",
            image=initial_cover,
            cursor="hand2" if on_show_details else "",
        )
        self._cover_label.grid(
            row=0,
            column=0,
            rowspan=6 if on_dismiss is not None else 5,
            sticky="n",
            padx=(12, 10),
            pady=12,
        )
        if on_show_details is not None:
            self._cover_label.bind("<Button-1>", lambda _e: self._open_details())

        if item.cover_url and item.cover_url not in _REMOTE_THUMB_CACHE:
            COVER_DOWNLOAD_POOL.submit(self._load_remote_cover)

        # Title row
        title_row = ctk.CTkFrame(self, fg_color="transparent")
        title_row.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=(12, 2))
        title_row.grid_columnconfigure(0, weight=1)

        display_title = item.title if len(item.title) <= 50 else item.title[:47].rstrip() + "..."
        self._title_label = ctk.CTkLabel(
            title_row,
            text=display_title,
            font=get_font(15, "bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
            wraplength=200,
            justify="left",
            cursor="hand2" if on_show_details else "",
        )
        self._title_label.grid(row=0, column=0, sticky="w")
        if on_show_details is not None:
            self._title_label.bind("<Button-1>", lambda _e: self._open_details())

        # Badges & metadata row
        meta_row = ctk.CTkFrame(self, fg_color="transparent")
        meta_row.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=(2, 4))

        if item.rank is not None:
            ctk.CTkLabel(
                meta_row,
                text=f"#{item.rank}",
                fg_color=("#FEF3C7", "#451A03"),
                text_color=("#B45309", "#FBBF24"),
                corner_radius=6,
                padx=6,
                pady=2,
                font=get_font(10, "bold"),
            ).pack(side="left", padx=(0, 5))

        is_manga = item.media_type == MediaType.MANGA
        ctk.CTkLabel(
            meta_row,
            text=item.media_type.value,
            fg_color=("#CCFBF1", "#134E4A") if is_manga else PALETTE["accent_soft"],
            text_color=("#0F766E", "#5EEAD4") if is_manga else PALETTE["accent_text"],
            corner_radius=6,
            padx=6,
            pady=2,
            font=get_font(10, "bold"),
        ).pack(side="left", padx=(0, 5))

        is_airing = item.release_status in ("Currently Airing", "Publishing")
        rel_color = ("#059669", "#10B981") if is_airing else ("#2563EB", "#3B82F6")
        ctk.CTkLabel(
            meta_row,
            text=item.release_status,
            fg_color=rel_color,
            text_color="#FFFFFF",
            corner_radius=6,
            padx=7,
            pady=2,
            font=ctk.CTkFont(size=11, weight="bold"),
        ).pack(side="left")

        countdown = item.airing_countdown_label
        if countdown:
            ctk.CTkLabel(
                meta_row,
                text=countdown,
                fg_color=("#FEF3C7", "#422006"),
                text_color=("#92400E", "#FCD34D"),
                corner_radius=6,
                padx=6,
                pady=2,
                font=get_font(10, "bold"),
            ).pack(side="left", padx=(5, 0))

        self._in_lib_badge = ctk.CTkLabel(
            meta_row,
            text="",
            fg_color=PALETTE["accent_soft"],
            text_color=PALETTE["accent_text"],
            corner_radius=6,
            padx=7,
            pady=2,
            font=ctk.CTkFont(size=11, weight="bold"),
        )

        meta_parts: list[str] = []
        if item.release_year is not None:
            meta_parts.append(str(item.release_year))
        meta_parts.append(item.episodes_label)
        if item.community_score is not None:
            meta_parts.append(f"★ {item.community_score:.1f}")

        self._meta_info_label = ctk.CTkLabel(
            meta_row,
            text=" • ".join(meta_parts),
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["text_secondary"],
        )

        # Genres (+ recommendation reason or format if present)
        extra_bits: list[str] = []
        if item.recommendation_reason:
            extra_bits.append(item.recommendation_reason)
        if item.format_type:
            extra_bits.append(item.format_type)
        if item.genres_text:
            extra_bits.append(item.genres_text)
        genres_text = "  •  ".join(extra_bits) if extra_bits else "No genres listed"
        if len(genres_text) > 54:
            genres_text = genres_text[:51].rstrip() + "..."
        ctk.CTkLabel(
            self,
            text=genres_text,
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["accent_text"],
            anchor="w",
        ).grid(row=2, column=1, sticky="ew", padx=(0, 12), pady=(0, 4))

        # Synopsis (with informative metadata fallback if provider omits synopsis)
        card_synopsis = item.synopsis
        if not card_synopsis:
            fallback_parts = [
                p
                for p in (
                    item.format_type or item.media_type.value,
                    str(item.release_year) if item.release_year else "",
                    item.episodes_label,
                    item.studios_or_authors,
                )
                if p
            ]
            card_synopsis = "  •  ".join(fallback_parts) if fallback_parts else "Click Details for more info."

        self._synopsis_label = ctk.CTkLabel(
            self,
            text=card_synopsis,
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text_secondary"],
            anchor="w",
            justify="left",
            wraplength=200,
        )
        self._synopsis_label.grid(row=3, column=1, sticky="ew", padx=(0, 12), pady=(0, 8))

        # Quick add buttons: Watching/Reading | Watched/Read | Want to Watch/Read (or Next to Watch)
        actions_row = ctk.CTkFrame(self, fg_color="transparent")
        actions_row.grid(
            row=4,
            column=1,
            sticky="ew",
            padx=(0, 12),
            pady=(0, 6 if self._on_dismiss is not None else 12),
        )

        self._quick_buttons: dict[AnimeStatus, tuple[str, ctk.CTkButton]] = {}
        planned_label = (
            ("Want to Read" if is_manga else "Want to Watch")
            if self._on_dismiss is not None
            else ("Next to Read" if is_manga else "Next to Watch")
        )
        if is_manga:
            quick_options: list[tuple[str, AnimeStatus]] = [
                (planned_label, AnimeStatus.PLANNED),
                ("Reading", AnimeStatus.WATCHING),
                ("Read", AnimeStatus.COMPLETED),
            ]
        else:
            quick_options = [
                (planned_label, AnimeStatus.PLANNED),
                ("Watching", AnimeStatus.WATCHING),
                ("Watched", AnimeStatus.COMPLETED),
            ]

        for label, target_status in quick_options:
            btn = ctk.CTkButton(
                actions_row,
                text=f"+ {label}",
                width=0,
                height=29,
                corner_radius=8,
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda s=target_status: on_quick_add(item, s),
            )
            btn.pack(side="left", padx=(0, 4))
            self._quick_buttons[target_status] = (label, btn)

        if self._on_dismiss is not None:
            decision_row = ctk.CTkFrame(self, fg_color="transparent")
            decision_row.grid(row=5, column=1, sticky="ew", padx=(0, 12), pady=(0, 12))

            self._dismiss_btn = ctk.CTkButton(
                decision_row,
                text="✕ Not Interested",
                width=0,
                height=28,
                corner_radius=8,
                fg_color="transparent",
                hover_color=PALETTE["danger_soft"],
                text_color=PALETTE["danger"],
                border_width=1,
                border_color=PALETTE["danger"],
                font=get_font(11, "bold"),
                command=lambda: self._on_dismiss(item),
            )
            self._dismiss_btn.pack(side="left")

            if self._on_show_details is not None:
                ctk.CTkButton(
                    decision_row,
                    text="Details",
                    width=0,
                    height=28,
                    corner_radius=8,
                    fg_color=PALETTE["accent_soft"],
                    hover_color=PALETTE["nav_hover"],
                    text_color=PALETTE["accent_text"],
                    font=get_font(11, "bold"),
                    command=self._open_details,
                ).pack(side="right")
        elif self._on_show_details is not None:
            ctk.CTkButton(
                actions_row,
                text="Details",
                width=0,
                height=29,
                corner_radius=8,
                fg_color=PALETTE["accent_soft"],
                hover_color=PALETTE["nav_hover"],
                text_color=PALETTE["accent_text"],
                font=ctk.CTkFont(size=11, weight="bold"),
                command=self._open_details,
            ).pack(side="right")

        self.bind("<Configure>", self._on_card_configure)
        self.update_existing_status(existing_status)

    def _open_details(self) -> None:
        if self._on_show_details is not None:
            self._on_show_details(self._item, self._current_cover_image)

    def _on_card_configure(self, event: object) -> None:
        width = getattr(event, "width", 0)
        if width <= 0:
            return
        scaling = ctk.ScalingTracker.get_widget_scaling(self)
        logical_card_w = width / max(scaling, 0.5)
        logical_available = max(160, int(logical_card_w - self._cover_size[0] - 56))
        if abs(logical_available - self._last_wrap_width) >= 6:
            self._last_wrap_width = logical_available
            self._title_label.configure(wraplength=logical_available)
            self._synopsis_label.configure(wraplength=logical_available)

    def update_existing_status(self, existing_status: Optional[AnimeStatus]) -> None:
        """Update library badge and quick-add button highlights in place."""
        self._meta_info_label.pack_forget()
        if existing_status is not None:
            self._in_lib_badge.configure(text=f"In Library: {existing_status.value}")
            self._in_lib_badge.pack(side="left", padx=(6, 0))
        else:
            self._in_lib_badge.pack_forget()
        self._meta_info_label.pack(side="left", padx=(6, 0))

        for target_status, (label, btn) in self._quick_buttons.items():
            is_selected = existing_status == target_status
            fg = STATUS_COLORS[target_status] if is_selected else PALETTE["bg_card_alt"]
            hover = STATUS_COLORS[target_status] if is_selected else PALETTE["accent"]
            txt = "#FFFFFF" if is_selected else PALETTE["text_primary"]
            prefix = "✓ " if is_selected else "+ "
            btn.configure(
                text=f"{prefix}{label}",
                fg_color=fg,
                hover_color=hover,
                text_color=txt,
                border_width=0 if is_selected else 1,
                border_color=PALETTE["border"],
            )

    def _load_remote_cover(self) -> None:
        pil_img: Optional[Image.Image] = self._client.fetch_image(self._item.cover_url)
        if pil_img is None:
            return
        resized = pil_img.resize(self._cover_size, Image.Resampling.LANCZOS)

        def _apply() -> None:
            ctk_img = ctk.CTkImage(light_image=resized, dark_image=resized, size=self._cover_size)
            if len(_REMOTE_THUMB_CACHE) > 250:
                _REMOTE_THUMB_CACHE.clear()
            _REMOTE_THUMB_CACHE[self._item.cover_url] = ctk_img
            self._apply_cover_if_alive(ctk_img)

        if self._dispatcher is not None:
            self._dispatcher.post(_apply)
        else:
            try:
                self.after(0, _apply)
            except Exception:
                pass

    def _apply_cover_if_alive(self, ctk_img: ctk.CTkImage) -> None:
        self._current_cover_image = ctk_img
        if self.winfo_exists() and self._cover_label.winfo_exists():
            self._cover_label.configure(image=ctk_img)


class DiscoverView(ctk.CTkFrame):
    """Browse currently airing and released anime and add them straight to your library."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        service: AnimeService,
        covers_dir: Path,
        catalog_client: Optional[AnimeCatalogClient] = None,
        on_library_changed: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self._service = service
        self._covers_dir = covers_dir
        self._client = catalog_client or AnimeCatalogClient()
        self._on_library_changed = on_library_changed

        self._items: list[CatalogItem] = []
        self._catalog_cards: dict[tuple[MediaType, str], CatalogCard] = {}
        self._card_positions: dict[tuple[MediaType, str], tuple[int, int, int]] = {}
        self._rendered_signature: Optional[tuple] = None
        self._active_sources: list[str] = []
        self._current_page = 1
        self._has_next_page = False
        self._is_loading = False
        self._is_loading_more = False
        self._error_message: Optional[str] = None
        self._fetch_seq = 0
        self._current_cols = 0
        self._last_resize_width = 0
        self._resize_after_id: Optional[str] = None
        self._loaded_once = False
        self._empty_state: Optional[EmptyState] = None
        self._dispatcher = MainThreadDispatcher(self)
        self._dispatcher.start()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 12))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="Discover Anime & Manga",
            font=ctk.CTkFont(size=26, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            header,
            text="Browse airing anime, publishing manga, and released titles to add to your library.",
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_secondary"],
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Toolbar
        toolbar = ctk.CTkFrame(
            self,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        toolbar.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 14))
        toolbar.grid_columnconfigure(0, weight=1)

        top_controls = ctk.CTkFrame(toolbar, fg_color="transparent")
        top_controls.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 8))

        self._media_type_var = ctk.StringVar(value=MediaType.ANIME.value)
        self._media_type_seg = ctk.CTkSegmentedButton(
            top_controls,
            values=MediaType.values(),
            variable=self._media_type_var,
            command=self._on_filter_changed,
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["bg_input"],
            unselected_hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            height=34,
        )
        self._media_type_seg.pack(side="left", padx=(0, 8))

        self._category_var = ctk.StringVar(value=CatalogCategory.AIRING.value)
        self._category_seg = ctk.CTkSegmentedButton(
            top_controls,
            values=CatalogCategory.values(),
            variable=self._category_var,
            command=self._on_filter_changed,
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["bg_input"],
            unselected_hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            height=34,
        )
        self._category_seg.pack(side="left", padx=(0, 8))

        # Seasonal controls (shown when Category == Seasonal)
        current_year = date.today().year
        current_month = date.today().month
        default_season = (
            AnimeSeason.WINTER
            if current_month <= 3
            else (
                AnimeSeason.SPRING
                if current_month <= 6
                else (AnimeSeason.SUMMER if current_month <= 9 else AnimeSeason.FALL)
            )
        )
        self._season_var = ctk.StringVar(value=default_season.value)
        self._season_menu = ctk.CTkOptionMenu(
            top_controls,
            values=AnimeSeason.values(),
            variable=self._season_var,
            command=self._on_filter_changed,
            height=34,
            width=102,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )

        years = [str(y) for y in range(current_year + 1, 1989, -1)]
        self._season_year_var = ctk.StringVar(value=str(current_year))
        self._season_year_menu = ctk.CTkOptionMenu(
            top_controls,
            values=years,
            variable=self._season_year_var,
            command=self._on_filter_changed,
            height=34,
            width=84,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )

        search_row = ctk.CTkFrame(toolbar, fg_color="transparent")
        search_row.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
        search_row.grid_columnconfigure(0, weight=1)

        self._search_var = ctk.StringVar(value="")
        self._search_entry = ctk.CTkEntry(
            search_row,
            textvariable=self._search_var,
            placeholder_text="Search anime or manga title (Enter)...",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._search_entry.bind("<Return>", lambda _event: self._start_new_query())

        self._genre_var = ctk.StringVar(value="All Genres")
        self._genre_menu = ctk.CTkOptionMenu(
            search_row,
            values=list(CATALOG_GENRES),
            variable=self._genre_var,
            command=self._on_filter_changed,
            height=36,
            width=130,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )
        self._genre_menu.grid(row=0, column=1, padx=(0, 8))

        self._sort_var = ctk.StringVar(value=CatalogSort.TRENDING.value)
        self._sort_menu = ctk.CTkOptionMenu(
            search_row,
            values=CatalogSort.values(),
            variable=self._sort_var,
            command=self._on_filter_changed,
            height=36,
            width=136,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )
        self._sort_menu.grid(row=0, column=2, padx=(0, 8))

        ctk.CTkButton(
            search_row,
            text="Search",
            command=self._start_new_query,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            height=36,
            width=82,
            corner_radius=10,
            font=get_font(12, "bold"),
        ).grid(row=0, column=3)
        self._sync_seasonal_controls()

        # Scrollable catalog area (infinite scroll enabled)
        self._scroll_area = SmoothScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            on_scroll_near_end=self._maybe_load_more,
        )
        self._scroll_area.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 6))
        self._scroll_area.bind("<Configure>", self._on_resize, add=True)

        # Slim infinite-scroll status footer
        status_bar = ctk.CTkFrame(self, fg_color="transparent")
        status_bar.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 12))
        status_bar.grid_columnconfigure(0, weight=1)

        self._page_label = ctk.CTkLabel(
            status_bar,
            text="",
            font=get_font(12, "bold"),
            text_color=PALETTE["text_secondary"],
            anchor="w",
        )
        self._page_label.grid(row=0, column=0, sticky="w")

        self._load_more_btn = ctk.CTkButton(
            status_bar,
            text="Load More",
            width=100,
            height=28,
            corner_radius=8,
            fg_color=PALETTE["bg_card"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["accent_text"],
            border_width=1,
            border_color=PALETTE["border"],
            font=get_font(11, "bold"),
            command=self._maybe_load_more,
        )
        self._update_status_bar()

    def refresh(self) -> None:
        """Refresh catalog status badges or fetch initial page on first visit."""
        if not self._loaded_once and not self._is_loading:
            self._loaded_once = True
            self.load_catalog()
            return
        if not self._is_loading and self._items:
            self._refresh_card_statuses()

    def _sync_seasonal_controls(self) -> None:
        is_seasonal = (
            self._category_var.get() == CatalogCategory.SEASONAL.value
            and self._media_type_var.get() == MediaType.ANIME.value
        )
        if is_seasonal:
            self._season_menu.pack(side="left", padx=(0, 6))
            self._season_year_menu.pack(side="left")
        else:
            self._season_menu.pack_forget()
            self._season_year_menu.pack_forget()

    def _on_filter_changed(self, _value: str) -> None:
        self._sync_seasonal_controls()
        self._start_new_query()

    def _start_new_query(self) -> None:
        self._current_page = 1
        self._has_next_page = False
        self._is_loading_more = False
        self._items = []
        self.load_catalog()

    def _maybe_load_more(self) -> None:
        """Automatically load the next catalog page when scrolling near the bottom."""
        if self._is_loading or self._is_loading_more or not self._has_next_page or self._error_message:
            return
        self._current_page += 1
        self._is_loading_more = True
        self._update_status_bar()
        self._fetch_page(append=True)

    def _update_status_bar(self) -> None:
        if self._is_loading:
            self._page_label.configure(text="Loading catalog...")
            self._load_more_btn.grid_remove()
            return
        if self._items:
            src_text = f" ({', '.join(self._active_sources)})" if self._active_sources else ""
            if self._is_loading_more:
                tail = "  •  Loading more..."
            elif self._has_next_page:
                tail = "  •  Scroll down to load more"
            else:
                tail = "  •  End of results"
            self._page_label.configure(text=f"Showing {len(self._items)} unique titles{src_text}{tail}")
            if self._has_next_page and not self._is_loading_more:
                self._load_more_btn.grid(row=0, column=1, sticky="e")
            else:
                self._load_more_btn.grid_remove()
        else:
            self._page_label.configure(text="")
            self._load_more_btn.grid_remove()

    def load_catalog(self) -> None:
        """Fetch page 1 asynchronously without blocking the UI thread."""
        self._is_loading = True
        self._is_loading_more = False
        self._error_message = None
        self._update_status_bar()
        self._render_content(reset_scroll=True)
        self._fetch_page(append=False)

    def _fetch_page(self, *, append: bool) -> None:
        self._fetch_seq += 1
        seq = self._fetch_seq

        media_type = MediaType(self._media_type_var.get())
        category = CatalogCategory(self._category_var.get())
        sort_by = CatalogSort(self._sort_var.get())
        genre = self._genre_var.get()
        season = AnimeSeason(self._season_var.get()) if category == CatalogCategory.SEASONAL else None
        season_year = int(self._season_year_var.get()) if category == CatalogCategory.SEASONAL else None
        query = self._search_var.get()
        page = self._current_page

        def worker() -> None:
            try:
                items, has_next = self._client.fetch_anime(
                    media_type=media_type,
                    category=category,
                    search_query=query,
                    sort_by=sort_by,
                    page=page,
                    per_page=12,
                    genre=genre,
                    season=season,
                    season_year=season_year,
                )
                sources = list(self._client.last_active_sources)
                self._dispatcher.post(
                    lambda: self._on_fetch_success(seq, items, has_next, sources, append)
                )
            except CatalogError as exc:
                msg = str(exc)
                self._dispatcher.post(lambda: self._on_fetch_error(seq, msg, append))
            except Exception as exc:  # pragma: no cover - defensive guard
                msg = f"Unexpected error: {exc}"
                self._dispatcher.post(lambda: self._on_fetch_error(seq, msg, append))

        COVER_DOWNLOAD_POOL.submit(worker)

    def _on_fetch_success(
        self,
        seq: int,
        items: list[CatalogItem],
        has_next: bool,
        sources: list[str],
        append: bool,
    ) -> None:
        if seq != self._fetch_seq or not self.winfo_exists():
            return
        self._is_loading = False
        self._is_loading_more = False
        self._has_next_page = has_next
        self._active_sources = sources
        self._error_message = None

        if append and self._items:
            existing_keys = {entry.unique_key for entry in self._items}
            new_items = [entry for entry in items if entry.unique_key not in existing_keys]
            self._items.extend(new_items)
            self._update_status_bar()
            self._render_content(reset_scroll=False)
        else:
            self._items = items
            self._update_status_bar()
            self._render_content(reset_scroll=True)

    def _on_fetch_error(self, seq: int, message: str, append: bool) -> None:
        if seq != self._fetch_seq or not self.winfo_exists():
            return
        self._is_loading = False
        self._is_loading_more = False
        if append and self._items:
            # Keep already-loaded cards visible if a scroll-more page failed temporarily.
            self._current_page = max(1, self._current_page - 1)
            self._update_status_bar()
            self._page_label.configure(text=f"Showing {len(self._items)} titles  •  Could not load more")
            return
        self._items = []
        self._has_next_page = False
        self._active_sources = []
        self._error_message = message
        self._update_status_bar()
        self._render_content(reset_scroll=True)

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
        return 2 if logical_width >= 880 else 1

    def _reflow_if_needed(self) -> None:
        self._resize_after_id = None
        cols = self._compute_columns()
        if cols != self._current_cols and self._items and not self._is_loading:
            self._render_content()

    def _library_status_index(self) -> dict[tuple[MediaType, str], tuple[int, AnimeStatus]]:
        """Map `(media_type, normalized_title)` in the user's library to `(id, status)`."""
        entries = self._service.list_anime()
        return {
            (entry.media_type, normalize_title_key(entry.title)): (int(entry.id), entry.status)
            for entry in entries
            if entry.id is not None and normalize_title_key(entry.title)
        }

    @staticmethod
    def _find_in_library(
        status_index: dict[tuple[MediaType, str], tuple[int, AnimeStatus]],
        item: CatalogItem,
    ) -> Optional[tuple[int, AnimeStatus]]:
        for candidate in (item.title, *item.aliases):
            norm = normalize_title_key(candidate)
            if norm and (item.media_type, norm) in status_index:
                return status_index[(item.media_type, norm)]
        return None

    def _handle_quick_add(self, item: CatalogItem, target_status: AnimeStatus) -> None:
        """Add the selected catalog anime/manga (or update its status) and cache its cover."""
        existing_map = self._library_status_index()
        existing = self._find_in_library(existing_map, item)

        if existing is not None:
            anime_id, _current_status = existing
            entry = self._service.get_anime(anime_id)
            if entry is not None:
                new_watched = entry.watched_episodes
                if target_status == AnimeStatus.COMPLETED and entry.total_episodes is not None:
                    new_watched = entry.total_episodes
                self._service.update_anime(
                    anime_id,
                    title=entry.title,
                    media_type=entry.media_type,
                    genre=entry.genre,
                    release_year=entry.release_year,
                    total_episodes=entry.total_episodes,
                    watched_episodes=new_watched,
                    status=target_status,
                    personal_rating=entry.personal_rating,
                    cover_image=entry.cover_image,
                    notes=entry.notes,
                    is_favorite=entry.is_favorite,
                )
        else:
            watched = item.total_episodes if (target_status == AnimeStatus.COMPLETED and item.total_episodes) else 0
            notes_text = (item.full_synopsis or item.synopsis).strip()
            created = self._service.add_anime(
                title=item.title,
                media_type=item.media_type,
                genre=item.genres_text,
                release_year=item.release_year,
                total_episodes=item.total_episodes,
                watched_episodes=watched,
                status=target_status,
                cover_image="",
                notes=notes_text,
            )
            # Download cover image in the background so the UI feels instantaneous.
            if created.id is not None and item.cover_url:
                created_id = created.id
                COVER_DOWNLOAD_POOL.submit(self._download_and_attach_cover, created_id, item)

        self._on_library_changed()
        self._refresh_card_statuses()

    def _refresh_card_statuses(self) -> None:
        """Update existing CatalogCard status badges in place without rebuilding the grid."""
        status_index = self._library_status_index()
        for item in self._items:
            card = self._catalog_cards.get(item.unique_key)
            if card is not None and card.winfo_exists():
                existing = self._find_in_library(status_index, item)
                card.update_existing_status(existing[1] if existing is not None else None)

    def _download_and_attach_cover(self, anime_id: int, item: CatalogItem) -> None:
        local_path = self._client.download_cover_to_disk(
            cover_url=item.cover_url,
            covers_dir=self._covers_dir,
            external_id=item.external_id,
            title=item.title,
        )
        if not local_path:
            return
        if not self._service.attach_cover_image(anime_id, local_path):
            return
        self._dispatcher.post(self._on_library_changed)

    def destroy(self) -> None:
        self._dispatcher.stop()
        super().destroy()

    def _render_content(self, *, reset_scroll: bool = False) -> None:
        if self._is_loading or self._error_message or not self._items:
            self._rendered_signature = None
            for card in self._catalog_cards.values():
                card.destroy()
            self._catalog_cards.clear()
            self._card_positions.clear()
            if self._empty_state is not None:
                self._empty_state.destroy()
                self._empty_state = None

            for col in range(2):
                self._scroll_area.grid_columnconfigure(col, weight=0, uniform="")
            self._scroll_area.grid_columnconfigure(0, weight=1)

            if self._is_loading:
                self._empty_state = EmptyState(
                    self._scroll_area,
                    title="Loading anime & manga catalog...",
                    message=f"Fetching {self._category_var.get().lower()} titles across sources.",
                )
            elif self._error_message:
                self._empty_state = EmptyState(
                    self._scroll_area,
                    title="Unable to load online catalog",
                    message=self._error_message,
                    primary_text="Retry",
                    on_primary=self.load_catalog,
                )
            else:
                self._empty_state = EmptyState(
                    self._scroll_area,
                    title="No titles found",
                    message="Try a different search term or switch between Anime/Manga and Airing/Released.",
                    primary_text="Reset Search",
                    on_primary=self._reset_search,
                )
            self._empty_state.grid(row=0, column=0, sticky="ew", padx=6, pady=12)
            refresh_scroll_region(self._scroll_area, reset_top=True)
            return

        if self._empty_state is not None:
            self._empty_state.destroy()
            self._empty_state = None

        cols = self._compute_columns()
        cols_changed = cols != self._current_cols
        self._current_cols = cols
        signature = (cols, tuple(item.unique_key for item in self._items))
        if signature == self._rendered_signature and self._catalog_cards:
            self._refresh_card_statuses()
            return

        self._rendered_signature = signature
        if cols_changed or not self._catalog_cards:
            for col in range(2):
                self._scroll_area.grid_columnconfigure(col, weight=0, uniform="")
            for col in range(cols):
                self._scroll_area.grid_columnconfigure(col, weight=1, uniform="catalog_cards")

        desired_keys = {item.unique_key for item in self._items}
        for stale_key in [k for k in self._catalog_cards if k not in desired_keys]:
            self._catalog_cards.pop(stale_key).destroy()
            self._card_positions.pop(stale_key, None)

        status_index = self._library_status_index()
        for idx, item in enumerate(self._items):
            row = idx // cols
            col = idx % cols
            key = item.unique_key
            pos_key = (cols, row, col)
            existing = self._find_in_library(status_index, item)
            existing_status = existing[1] if existing is not None else None

            card = self._catalog_cards.get(key)
            if card is None:
                card = CatalogCard(
                    self._scroll_area,
                    item=item,
                    existing_status=existing_status,
                    catalog_client=self._client,
                    on_quick_add=self._handle_quick_add,
                    on_show_details=self._open_catalog_details,
                    dispatcher=self._dispatcher,
                )
                self._catalog_cards[key] = card
            else:
                card.update_existing_status(existing_status)

            if self._card_positions.get(key) != pos_key:
                card.grid(row=row, column=col, sticky="nsew", padx=6, pady=(0, 12))
                self._card_positions[key] = pos_key

        refresh_scroll_region(self._scroll_area, reset_top=reset_scroll)

    def _open_catalog_details(self, item: CatalogItem, cover: Optional[ctk.CTkImage]) -> None:
        existing = self._find_in_library(self._library_status_index(), item)
        CatalogDetailDialog(
            self.winfo_toplevel(),
            item=item,
            existing_status=existing[1] if existing is not None else None,
            cover_image=cover,
            on_quick_add=self._handle_quick_add,
        )

    def _reset_search(self) -> None:
        self._search_var.set("")
        self._start_new_query()
