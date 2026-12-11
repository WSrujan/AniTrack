"""Personalized Recommendations view for both Anime and Manga."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

import customtkinter as ctk

from anitrack.catalog import AnimeCatalogClient, CatalogError, CatalogItem, normalize_title_key
from anitrack.models import AnimeStatus, MediaType
from anitrack.service import AnimeService
from anitrack.ui.components.dialogs import CatalogDetailDialog
from anitrack.ui.components.empty_state import EmptyState
from anitrack.ui.theme import (
    COVER_DOWNLOAD_POOL,
    PALETTE,
    MainThreadDispatcher,
    SmoothScrollableFrame,
    refresh_scroll_region,
)
from anitrack.ui.views.discover_view import CatalogCard


class RecommendationsView(ctk.CTkFrame):
    """Generates and displays Anime & Manga recommendations based on the user's library."""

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
        self._empty_state: Optional[EmptyState] = None
        self._rendered_signature: Optional[tuple] = None
        self._active_sources: list[str] = []
        self._is_loading = False
        self._error_message: Optional[str] = None
        self._fetch_seq = 0
        self._current_cols = 0
        self._last_resize_width = 0
        self._resize_after_id: Optional[str] = None
        self._loaded_once = False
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
            text="Recommendations",
            font=ctk.CTkFont(size=26, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self._subtitle_label = ctk.CTkLabel(
            header,
            text="Personalized anime & manga suggestions tailored to your library.",
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_secondary"],
            anchor="w",
        )
        self._subtitle_label.grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Toolbar
        toolbar = ctk.CTkFrame(
            self,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        toolbar.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 14))
        toolbar.grid_columnconfigure(1, weight=1)

        self._filter_var = ctk.StringVar(value="All")
        self._filter_seg = ctk.CTkSegmentedButton(
            toolbar,
            values=["All", MediaType.ANIME.value, MediaType.MANGA.value],
            variable=self._filter_var,
            command=lambda _val: self.load_recommendations(),
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["bg_input"],
            unselected_hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            height=34,
        )
        self._filter_seg.grid(row=0, column=0, padx=(12, 8), pady=12)

        self._source_label = ctk.CTkLabel(
            toolbar,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=PALETTE["text_muted"],
            anchor="w",
        )
        self._source_label.grid(row=0, column=1, sticky="ew", padx=6, pady=12)

        btn_group = ctk.CTkFrame(toolbar, fg_color="transparent")
        btn_group.grid(row=0, column=2, padx=(6, 12), pady=12)

        self._reset_hidden_btn = ctk.CTkButton(
            btn_group,
            text="Reset Hidden (0)",
            command=self._handle_reset_dismissed,
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_secondary"],
            border_width=1,
            border_color=PALETTE["border"],
            height=34,
            width=0,
            corner_radius=10,
            font=ctk.CTkFont(size=12),
        )

        ctk.CTkButton(
            btn_group,
            text="↻ Refresh Picks",
            command=self.load_recommendations,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            height=34,
            width=126,
            corner_radius=10,
            font=ctk.CTkFont(size=12, weight="bold"),
        ).pack(side="right")
        self._sync_reset_hidden_button()

        # Scrollable recommendations grid
        self._scroll_area = SmoothScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self._scroll_area.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 14))
        self._scroll_area.bind("<Configure>", self._on_resize, add=True)

    def refresh(self) -> None:
        """Load recommendations on first visit or refresh status badges cleanly."""
        if not self._loaded_once and not self._is_loading:
            self._loaded_once = True
            self.load_recommendations()
            return
        if not self._is_loading and self._items:
            self._refresh_card_statuses()

    def load_recommendations(self) -> None:
        """Analyze user library taste and fetch fresh Anime & Manga recommendations."""
        self._fetch_seq += 1
        seq = self._fetch_seq
        self._is_loading = True
        self._error_message = None

        seeds, top_genres, exclude_keys = self._service.get_recommendation_profile()
        if seeds:
            seed_preview = ", ".join(title for _mt, title in seeds[:2])
            self._subtitle_label.configure(
                text=f"Tailored from your library ({seed_preview}) across Anime & Manga."
            )
        else:
            self._subtitle_label.configure(
                text="Starter picks — add or rate anime & manga to personalize recommendations!"
            )

        filter_val = self._filter_var.get()
        target_type: Optional[MediaType] = (
            None if filter_val == "All" else MediaType(filter_val)
        )
        self._source_label.configure(text="Fetching picks...")
        self._render_content(reset_scroll=True)

        def worker() -> None:
            try:
                items, sources = self._client.fetch_recommendations(
                    seed_entries=seeds,
                    top_genres=top_genres,
                    exclude_keys=exclude_keys,
                    target_media_type=target_type,
                )
                self._dispatcher.post(lambda: self._on_fetch_success(seq, items, sources))
            except CatalogError as exc:
                msg = str(exc)
                self._dispatcher.post(lambda: self._on_fetch_error(seq, msg))
            except Exception as exc:  # pragma: no cover - defensive guard
                msg = f"Unexpected error: {exc}"
                self._dispatcher.post(lambda: self._on_fetch_error(seq, msg))

        COVER_DOWNLOAD_POOL.submit(worker)

    def _on_fetch_success(
        self,
        seq: int,
        items: list[CatalogItem],
        sources: list[str],
    ) -> None:
        if seq != self._fetch_seq or not self.winfo_exists():
            return
        self._is_loading = False
        self._items = items
        self._active_sources = sources
        self._error_message = None
        src_text = f"Sources: {', '.join(sources)}" if sources else ""
        self._source_label.configure(text=f"{len(items)} recommendations  •  {src_text}".strip(" •"))
        self._render_content(reset_scroll=True)

    def _on_fetch_error(self, seq: int, message: str) -> None:
        if seq != self._fetch_seq or not self.winfo_exists():
            return
        self._is_loading = False
        self._items = []
        self._active_sources = []
        self._error_message = message
        self._source_label.configure(text="")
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
        existing_map = self._library_status_index()
        existing = self._find_in_library(existing_map, item)

        if existing is not None:
            anime_id, _ = existing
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
            notes_source = (item.full_synopsis or item.synopsis).strip()
            created = self._service.add_anime(
                title=item.title,
                media_type=item.media_type,
                genre=item.genres_text,
                release_year=item.release_year,
                total_episodes=item.total_episodes,
                watched_episodes=watched,
                status=target_status,
                cover_image="",
                notes=notes_source,
            )
            if created.id is not None and item.cover_url:
                created_id = created.id
                COVER_DOWNLOAD_POOL.submit(self._download_and_attach_cover, created_id, item)

        self._on_library_changed()
        self._refresh_card_statuses()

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

    def _refresh_card_statuses(self) -> None:
        status_index = self._library_status_index()
        for item in self._items:
            card = self._catalog_cards.get(item.unique_key)
            if card is not None and card.winfo_exists():
                existing = self._find_in_library(status_index, item)
                card.update_existing_status(existing[1] if existing is not None else None)

    def _sync_reset_hidden_button(self) -> None:
        hidden_count = self._service.count_dismissed_recommendations()
        if hidden_count > 0:
            self._reset_hidden_btn.configure(text=f"Reset Hidden ({hidden_count})")
            self._reset_hidden_btn.pack(side="left", padx=(0, 8))
        else:
            self._reset_hidden_btn.pack_forget()

    def _handle_dismiss(self, item: CatalogItem) -> None:
        """Persist dismissal ('Not Interested') and remove the card cleanly."""
        self._service.dismiss_recommendation(item.media_type, item.title)
        key = item.unique_key
        self._items = [entry for entry in self._items if entry.unique_key != key]
        self._sync_reset_hidden_button()
        src_text = f"Sources: {', '.join(self._active_sources)}" if self._active_sources else ""
        self._source_label.configure(
            text=f"{len(self._items)} recommendations  •  {src_text}".strip(" •")
        )
        self._render_content(reset_scroll=False)

    def _handle_reset_dismissed(self) -> None:
        self._service.clear_dismissed_recommendations()
        self._sync_reset_hidden_button()
        self.load_recommendations()

    def _open_details(self, item: CatalogItem, cover: Optional[ctk.CTkImage]) -> None:
        existing = self._find_in_library(self._library_status_index(), item)
        CatalogDetailDialog(
            self.winfo_toplevel(),
            item=item,
            existing_status=existing[1] if existing is not None else None,
            cover_image=cover,
            on_quick_add=self._handle_quick_add,
            on_dismiss=self._handle_dismiss,
        )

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
                    title="Generating recommendations...",
                    message="Analyzing your library taste and gathering anime & manga picks.",
                )
            elif self._error_message:
                self._empty_state = EmptyState(
                    self._scroll_area,
                    title="Unable to load recommendations",
                    message=self._error_message,
                    primary_text="Retry",
                    on_primary=self.load_recommendations,
                )
            else:
                self._empty_state = EmptyState(
                    self._scroll_area,
                    title="No new recommendations right now",
                    message="Try switching between All, Anime, or Manga, or refresh your picks.",
                    primary_text="Refresh Picks",
                    on_primary=self.load_recommendations,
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
                self._scroll_area.grid_columnconfigure(col, weight=1, uniform="rec_cards")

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
                    on_show_details=self._open_details,
                    on_dismiss=self._handle_dismiss,
                    dispatcher=self._dispatcher,
                )
                self._catalog_cards[key] = card
            else:
                card.update_existing_status(existing_status)

            if self._card_positions.get(key) != pos_key:
                card.grid(row=row, column=col, sticky="nsew", padx=6, pady=(0, 12))
                self._card_positions[key] = pos_key

        refresh_scroll_region(self._scroll_area, reset_top=reset_scroll)
