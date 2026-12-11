"""Modal dialogs for adding/editing anime entries and confirming deletions."""

from __future__ import annotations

from tkinter import filedialog
from typing import Any, Callable, Optional

import customtkinter as ctk

from anitrack.catalog import CatalogItem
from anitrack.models import Anime, AnimeStatus, MediaType, ValidationError
from anitrack.ui.theme import PALETTE, STATUS_COLORS, load_cover_ctk_image


def _center_toplevel(window: ctk.CTkToplevel, parent: ctk.CTkBaseClass, width: int, height: int) -> None:
    """Center a modal dialog over its parent window."""
    parent.update_idletasks()
    px = parent.winfo_rootx()
    py = parent.winfo_rooty()
    pw = parent.winfo_width()
    ph = parent.winfo_height()
    x = max(0, px + (pw - width) // 2)
    y = max(0, py + (ph - height) // 2)
    window.geometry(f"{width}x{height}+{x}+{y}")


class ConfirmDeleteDialog(ctk.CTkToplevel):
    """Confirmation dialog shown before deleting an anime record."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        anime_title: str,
        on_confirm: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color=PALETTE["bg_window"])
        self._on_confirm = on_confirm

        self.title("Confirm Deletion")
        self.resizable(False, False)
        self.transient(master)
        _center_toplevel(self, master, 420, 210)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        card = ctk.CTkFrame(
            self,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        card.grid(row=0, column=0, sticky="nsew", padx=16, pady=16)
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            card,
            text="Remove Anime from Library?",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 6))

        ctk.CTkLabel(
            card,
            text=f"Are you sure you want to delete \"{anime_title}\"? This action cannot be undone.",
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_secondary"],
            wraplength=340,
            justify="left",
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 18))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.grid(row=2, column=0, sticky="e", padx=20, pady=(0, 18))

        ctk.CTkButton(
            btn_row,
            text="Cancel",
            command=self.destroy,
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            width=96,
            height=34,
            corner_radius=8,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btn_row,
            text="Delete",
            command=self._confirm,
            fg_color=PALETTE["danger"],
            hover_color=PALETTE["danger_hover"],
            width=96,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(side="left")

        self.bind("<Escape>", lambda _event: self.destroy())
        self.after(20, self.grab_set)
        self.after(30, self.focus_force)

    def _confirm(self) -> None:
        self.destroy()
        self._on_confirm()


class AnimeFormDialog(ctk.CTkToplevel):
    """Modal dialog for creating or editing an anime entry with inline validation."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        on_submit: Callable[[dict[str, Any]], None],
        anime: Optional[Anime] = None,
    ) -> None:
        super().__init__(master, fg_color=PALETTE["bg_window"])
        self._on_submit = on_submit
        self._anime = anime

        is_edit = anime is not None
        self.title("Edit Library Entry" if is_edit else "Add Anime or Manga")
        self.minsize(520, 650)
        self.transient(master)
        _center_toplevel(self, master, 560, 700)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        container = ctk.CTkScrollableFrame(
            self,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        container.grid(row=0, column=0, sticky="nsew", padx=16, pady=(16, 10))
        container.grid_columnconfigure(0, weight=1)
        container.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            container,
            text="Edit Entry Details" if is_edit else "Add Anime or Manga",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=16, pady=(12, 12))

        # Error banner (hidden until needed)
        self._error_frame = ctk.CTkFrame(
            container,
            fg_color=PALETTE["danger_soft"],
            border_color=PALETTE["danger"],
            border_width=1,
            corner_radius=8,
        )
        self._error_label = ctk.CTkLabel(
            self._error_frame,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=PALETTE["danger"],
            wraplength=460,
            justify="left",
            anchor="w",
        )
        self._error_label.pack(fill="x", padx=12, pady=8)

        # Media Type (Anime | Manga)
        self._add_label(container, "Media Type", row=2, col=0, colspan=2)
        self._media_type_var = ctk.StringVar(
            value=anime.media_type.value if anime else MediaType.ANIME.value
        )
        self._media_type_seg = ctk.CTkSegmentedButton(
            container,
            values=MediaType.values(),
            variable=self._media_type_var,
            command=lambda _val: self._update_unit_labels(),
            selected_color=PALETTE["accent"],
            selected_hover_color=PALETTE["accent_hover"],
            unselected_color=PALETTE["bg_input"],
            unselected_hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            height=34,
        )
        self._media_type_seg.grid(row=3, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 10))

        # Title
        self._add_label(container, "Title *", row=4, col=0, colspan=2)
        self._title_entry = ctk.CTkEntry(
            container,
            placeholder_text="e.g., Frieren: Beyond Journey's End",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._title_entry.grid(row=5, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 10))

        # Genre & Year
        self._add_label(container, "Genres (comma-separated)", row=6, col=0)
        self._add_label(container, "Release Year", row=6, col=1)

        self._genre_entry = ctk.CTkEntry(
            container,
            placeholder_text="Action, Fantasy, Drama",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._genre_entry.grid(row=7, column=0, sticky="ew", padx=(16, 8), pady=(0, 10))

        self._year_entry = ctk.CTkEntry(
            container,
            placeholder_text="e.g., 2024",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._year_entry.grid(row=7, column=1, sticky="ew", padx=(8, 16), pady=(0, 10))

        # Status & Rating
        self._add_label(container, "Status", row=8, col=0)
        self._add_label(container, "Personal Rating (0.0 – 10.0)", row=8, col=1)

        self._status_var = ctk.StringVar(
            value=anime.status.value if anime else AnimeStatus.WATCHING.value
        )
        self._status_menu = ctk.CTkOptionMenu(
            container,
            values=AnimeStatus.values(),
            variable=self._status_var,
            height=36,
            fg_color=PALETTE["bg_input"],
            button_color=PALETTE["accent"],
            button_hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_primary"],
        )
        self._status_menu.grid(row=9, column=0, sticky="ew", padx=(16, 8), pady=(0, 10))

        self._rating_entry = ctk.CTkEntry(
            container,
            placeholder_text="Optional (e.g., 9.2)",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._rating_entry.grid(row=9, column=1, sticky="ew", padx=(8, 16), pady=(0, 10))

        # Episodes / Chapters row
        self._watched_label = self._add_label(container, "Watched Episodes", row=10, col=0)
        self._total_label = self._add_label(container, "Total Episodes", row=10, col=1)

        self._watched_entry = ctk.CTkEntry(
            container,
            placeholder_text="0",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._watched_entry.grid(row=11, column=0, sticky="ew", padx=(16, 8), pady=(0, 8))

        self._total_entry = ctk.CTkEntry(
            container,
            placeholder_text="e.g., 24",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._total_entry.grid(row=11, column=1, sticky="ew", padx=(8, 16), pady=(0, 8))

        # Ongoing & Favorite checkboxes
        self._ongoing_var = ctk.BooleanVar(
            value=anime.is_ongoing if anime else False
        )
        self._ongoing_check = ctk.CTkCheckBox(
            container,
            text="Ongoing (unknown total episodes)",
            variable=self._ongoing_var,
            command=self._toggle_ongoing,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["text_secondary"],
            font=ctk.CTkFont(size=12),
        )
        self._ongoing_check.grid(row=12, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 8))

        self._favorite_var = ctk.BooleanVar(value=anime.is_favorite if anime else False)
        self._favorite_check = ctk.CTkCheckBox(
            container,
            text="Mark as Favorite",
            variable=self._favorite_var,
            fg_color=PALETTE["favorite_on"],
            hover_color=PALETTE["favorite_on"],
            text_color=PALETTE["text_secondary"],
            font=ctk.CTkFont(size=12),
        )
        self._favorite_check.grid(row=13, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 12))

        # Rewatch/Reread count & Start/Finish dates (MAL-style tracking)
        self._rewatch_label = self._add_label(container, "Rewatches", row=14, col=0)
        self._add_label(container, "Start Date (YYYY-MM-DD)", row=14, col=1)

        self._rewatch_entry = ctk.CTkEntry(
            container,
            placeholder_text="0",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._rewatch_entry.grid(row=15, column=0, sticky="ew", padx=(16, 8), pady=(0, 10))

        self._start_date_entry = ctk.CTkEntry(
            container,
            placeholder_text="Optional (e.g., 2026-01-15)",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._start_date_entry.grid(row=15, column=1, sticky="ew", padx=(8, 16), pady=(0, 10))

        self._add_label(container, "Finish Date (YYYY-MM-DD)", row=16, col=0, colspan=2)
        self._finish_date_entry = ctk.CTkEntry(
            container,
            placeholder_text="Optional (e.g., 2026-04-02)",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._finish_date_entry.grid(row=17, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 10))

        # Cover image picker
        self._add_label(container, "Cover Image Path (optional)", row=18, col=0, colspan=2)
        cover_row = ctk.CTkFrame(container, fg_color="transparent")
        cover_row.grid(row=19, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 10))
        cover_row.grid_columnconfigure(0, weight=1)

        self._cover_entry = ctk.CTkEntry(
            cover_row,
            placeholder_text="Leave blank for automatic placeholder cover",
            height=36,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
        )
        self._cover_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkButton(
            cover_row,
            text="Browse...",
            width=86,
            height=36,
            command=self._browse_cover,
            fg_color=PALETTE["accent_soft"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["accent_text"],
            font=ctk.CTkFont(size=12, weight="bold"),
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkButton(
            cover_row,
            text="Clear",
            width=64,
            height=36,
            command=lambda: self._cover_entry.delete(0, "end"),
            fg_color=PALETTE["bg_card_alt"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_secondary"],
            border_width=1,
            border_color=PALETTE["border"],
            font=ctk.CTkFont(size=12),
        ).grid(row=0, column=2)

        # Notes
        self._add_label(container, "Personal Notes", row=20, col=0, colspan=2)
        self._notes_box = ctk.CTkTextbox(
            container,
            height=96,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=8,
            wrap="word",
        )
        self._notes_box.grid(row=21, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 12))

        # Action footer outside scrollable frame
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 16))
        footer.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            footer,
            text="Cancel",
            command=self.destroy,
            fg_color=PALETTE["bg_card"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            width=108,
            height=38,
            corner_radius=10,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            footer,
            text="Save Changes" if is_edit else "Save Entry",
            command=self._submit,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            width=136,
            height=38,
            corner_radius=10,
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(side="right")

        if anime is not None:
            self._populate(anime)
        else:
            self._watched_entry.insert(0, "0")
            self._rewatch_entry.insert(0, "0")
            self._toggle_ongoing()
        self._update_unit_labels()

        self.bind("<Escape>", lambda _event: self.destroy())
        self.after(20, self.grab_set)
        self.after(30, self._title_entry.focus_set)

    @staticmethod
    def _add_label(
        parent: ctk.CTkBaseClass,
        text: str,
        *,
        row: int,
        col: int,
        colspan: int = 1,
    ) -> ctk.CTkLabel:
        padx = (16, 16) if colspan == 2 else ((16, 8) if col == 0 else (8, 16))
        lbl = ctk.CTkLabel(
            parent,
            text=text,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=PALETTE["text_secondary"],
            anchor="w",
        )
        lbl.grid(row=row, column=col, columnspan=colspan, sticky="ew", padx=padx, pady=(0, 4))
        return lbl

    def _update_unit_labels(self) -> None:
        is_manga = self._media_type_var.get() == MediaType.MANGA.value
        self._watched_label.configure(text="Read Chapters" if is_manga else "Watched Episodes")
        self._total_label.configure(text="Total Chapters" if is_manga else "Total Episodes")
        self._rewatch_label.configure(text="Times Reread" if is_manga else "Times Rewatched")
        self._ongoing_check.configure(
            text="Ongoing manga (unknown total chapters)"
            if is_manga
            else "Ongoing anime (unknown total episodes)"
        )
        if not self._ongoing_var.get():
            self._total_entry.configure(placeholder_text="e.g., 120" if is_manga else "e.g., 24")

    def _populate(self, anime: Anime) -> None:
        self._title_entry.insert(0, anime.title)
        if anime.genre:
            self._genre_entry.insert(0, anime.genre)
        if anime.release_year is not None:
            self._year_entry.insert(0, str(anime.release_year))
        if anime.personal_rating is not None:
            self._rating_entry.insert(0, f"{anime.personal_rating:g}")
        self._watched_entry.insert(0, str(anime.watched_episodes))
        if anime.total_episodes is not None:
            self._total_entry.insert(0, str(anime.total_episodes))
        self._rewatch_entry.insert(0, str(anime.rewatch_count))
        if anime.start_date:
            self._start_date_entry.insert(0, anime.start_date)
        if anime.finish_date:
            self._finish_date_entry.insert(0, anime.finish_date)
        if anime.cover_image:
            self._cover_entry.insert(0, anime.cover_image)
        if anime.notes:
            self._notes_box.insert("1.0", anime.notes)
        self._toggle_ongoing()

    def _toggle_ongoing(self) -> None:
        if self._ongoing_var.get():
            self._total_entry.delete(0, "end")
            self._total_entry.configure(state="disabled", placeholder_text="Unknown (Ongoing)")
        else:
            self._total_entry.configure(state="normal", placeholder_text="e.g., 24")

    def _browse_cover(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self,
            title="Select Cover Image",
            filetypes=[
                ("Image files", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("All files", "*.*"),
            ],
        )
        if selected:
            self._cover_entry.delete(0, "end")
            self._cover_entry.insert(0, selected)

    def _show_error(self, message: str) -> None:
        self._error_label.configure(text=message)
        self._error_frame.grid(row=1, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 12))

    def _submit(self) -> None:
        total_raw: Optional[str] = None if self._ongoing_var.get() else self._total_entry.get().strip()
        if not self._ongoing_var.get() and total_raw == "":
            total_raw = None

        payload: dict[str, Any] = {
            "title": self._title_entry.get(),
            "media_type": self._media_type_var.get(),
            "genre": self._genre_entry.get(),
            "release_year": self._year_entry.get().strip() or None,
            "total_episodes": total_raw,
            "watched_episodes": self._watched_entry.get().strip() or "0",
            "status": self._status_var.get(),
            "personal_rating": self._rating_entry.get().strip() or None,
            "cover_image": self._cover_entry.get(),
            "notes": self._notes_box.get("1.0", "end").strip(),
            "is_favorite": self._favorite_var.get(),
            "rewatch_count": self._rewatch_entry.get().strip() or "0",
            "start_date": self._start_date_entry.get().strip(),
            "finish_date": self._finish_date_entry.get().strip(),
        }

        try:
            self._on_submit(payload)
        except ValidationError as exc:
            self._show_error(str(exc))
            return
        except Exception as exc:  # pragma: no cover - defensive UI guard
            self._show_error(f"Could not save anime: {exc}")
            return

        self.destroy()


class LibraryDetailDialog(ctk.CTkToplevel):
    """Rich detail modal for viewing full metadata, notes, and quick progress for a library entry."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        anime: Anime,
        on_increment: Callable[[int, int], Optional[Anime]],
        on_toggle_favorite: Callable[[int], Optional[Anime]],
        on_rewatch: Optional[Callable[[int, int], Optional[Anime]]] = None,
        on_quick_update: Optional[Callable[[int, AnimeStatus, Optional[float]], Optional[Anime]]] = None,
        on_edit: Callable[[Anime], None],
        on_delete: Callable[[Anime], None],
    ) -> None:
        super().__init__(master, fg_color=PALETTE["bg_window"])
        self._anime = anime
        self._on_increment = on_increment
        self._on_toggle_favorite = on_toggle_favorite
        self._on_rewatch = on_rewatch
        self._on_quick_update = on_quick_update

        self.title(anime.title)
        self.minsize(560, 520)
        self.transient(master)
        _center_toplevel(self, master, 640, 580)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        body = ctk.CTkScrollableFrame(
            self,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        body.grid(row=0, column=0, sticky="nsew", padx=16, pady=(16, 10))
        body.grid_columnconfigure(1, weight=1)

        cover_img = load_cover_ctk_image(anime.cover_image, anime.title, size=(156, 222))
        ctk.CTkLabel(body, text="", image=cover_img).grid(
            row=0, column=0, rowspan=5, sticky="n", padx=(16, 18), pady=16
        )

        # Title + Favorite
        top_row = ctk.CTkFrame(body, fg_color="transparent")
        top_row.grid(row=0, column=1, sticky="ew", padx=(0, 16), pady=(16, 6))
        top_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top_row,
            text=anime.title,
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=PALETTE["text_primary"],
            wraplength=360,
            justify="left",
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        # Badges
        badges = ctk.CTkFrame(body, fg_color="transparent")
        badges.grid(row=1, column=1, sticky="ew", padx=(0, 16), pady=(0, 8))

        is_manga = anime.media_type == MediaType.MANGA
        ctk.CTkLabel(
            badges,
            text=anime.media_type.value,
            fg_color=("#CCFBF1", "#134E4A") if is_manga else PALETTE["accent_soft"],
            text_color=("#0F766E", "#5EEAD4") if is_manga else PALETTE["accent_text"],
            corner_radius=6,
            padx=8,
            pady=3,
            font=ctk.CTkFont(size=11, weight="bold"),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkLabel(
            badges,
            text=anime.status.value,
            fg_color=STATUS_COLORS[anime.status],
            text_color="#FFFFFF",
            corner_radius=6,
            padx=8,
            pady=3,
            font=ctk.CTkFont(size=11, weight="bold"),
        ).pack(side="left", padx=(0, 6))

        if anime.is_ongoing:
            ctk.CTkLabel(
                badges,
                text="Ongoing",
                fg_color=PALETTE["accent_soft"],
                text_color=PALETTE["accent_text"],
                corner_radius=6,
                padx=8,
                pady=3,
                font=ctk.CTkFont(size=11, weight="bold"),
            ).pack(side="left")

        # Metadata facts
        meta_lines: list[str] = []
        if anime.release_year is not None:
            meta_lines.append(f"Release Year: {anime.release_year}")
        rating_txt = f"★ {anime.personal_rating:.1f} / 10" if anime.personal_rating is not None else "Unrated"
        meta_lines.append(f"Personal Rating: {rating_txt}")
        rewatch_label = "Times Reread" if is_manga else "Times Rewatched"
        meta_lines.append(f"{rewatch_label}: {anime.rewatch_count}")
        if anime.start_date or anime.finish_date:
            s_txt = anime.start_date or "—"
            f_txt = anime.finish_date or "—"
            meta_lines.append(f"Dates: {s_txt} → {f_txt}")
        meta_lines.append(f"Favorite: {'Yes ♥' if anime.is_favorite else 'No'}")
        if anime.genres_list:
            meta_lines.append(f"Genres: {', '.join(anime.genres_list)}")
        else:
            meta_lines.append("Genres: None tagged")

        self._meta_detail_lbl = ctk.CTkLabel(
            body,
            text="\n".join(meta_lines),
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_secondary"],
            justify="left",
            anchor="w",
            wraplength=380,
        )
        self._meta_detail_lbl.grid(row=2, column=1, sticky="ew", padx=(0, 16), pady=(0, 10))

        # Progress bar + quick step buttons
        prog_box = ctk.CTkFrame(
            body,
            fg_color=PALETTE["bg_card_alt"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=10,
        )
        prog_box.grid(row=3, column=1, sticky="ew", padx=(0, 16), pady=(0, 12))
        prog_box.grid_columnconfigure(0, weight=1)

        pct = f"{anime.progress_percent}%" if anime.progress_percent is not None else "Ongoing"
        self._progress_lbl = ctk.CTkLabel(
            prog_box,
            text=f"Progress: {anime.episodes_display}  ({pct})",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        )
        self._progress_lbl.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))

        self._progress_bar = ctk.CTkProgressBar(
            prog_box,
            height=9,
            corner_radius=5,
            fg_color=PALETTE["progress_track"],
            progress_color=STATUS_COLORS[anime.status],
        )
        self._progress_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))
        self._progress_bar.set(anime.progress_ratio if anime.progress_ratio is not None else 0.45)

        if anime.id is not None:
            aid = anime.id
            step_row = ctk.CTkFrame(prog_box, fg_color="transparent")
            step_row.grid(row=2, column=0, sticky="w", padx=12, pady=(0, 10))

            for label, delta in (("−1", -1), ("+1", 1), ("+5", 5)):
                ctk.CTkButton(
                    step_row,
                    text=label,
                    width=44,
                    height=28,
                    corner_radius=8,
                    fg_color=PALETTE["accent"] if delta > 0 else PALETTE["bg_card"],
                    hover_color=PALETTE["accent_hover"] if delta > 0 else PALETTE["nav_hover"],
                    text_color="#FFFFFF" if delta > 0 else PALETTE["text_primary"],
                    border_width=0 if delta > 0 else 1,
                    border_color=PALETTE["border"],
                    font=ctk.CTkFont(size=12, weight="bold"),
                    command=lambda d=delta: self._step_live(aid, d),
                ).pack(side="left", padx=(0, 6))

            self._fav_detail_btn = ctk.CTkButton(
                step_row,
                text="♥ Unfavorite" if anime.is_favorite else "♡ Favorite",
                width=100,
                height=28,
                corner_radius=8,
                fg_color=PALETTE["bg_card"],
                hover_color=PALETTE["nav_hover"],
                text_color=PALETTE["favorite_on"] if anime.is_favorite else PALETTE["text_secondary"],
                border_width=1,
                border_color=PALETTE["border"],
                font=ctk.CTkFont(size=12, weight="bold"),
                command=lambda: self._fav_live(aid),
            )
            self._fav_detail_btn.pack(side="left", padx=(4, 0))

            if self._on_rewatch is not None:
                rw_text = "+1 Reread" if is_manga else "+1 Rewatch"
                ctk.CTkButton(
                    step_row,
                    text=rw_text,
                    width=88,
                    height=28,
                    corner_radius=8,
                    fg_color=PALETTE["accent_soft"],
                    hover_color=PALETTE["nav_hover"],
                    text_color=PALETTE["accent_text"],
                    font=ctk.CTkFont(size=12, weight="bold"),
                    command=lambda: self._rewatch_live(aid),
                ).pack(side="left", padx=(6, 0))

            if self._on_quick_update is not None:
                quick_row = ctk.CTkFrame(prog_box, fg_color="transparent")
                quick_row.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 10))

                ctk.CTkLabel(
                    quick_row,
                    text="Status:",
                    font=ctk.CTkFont(size=12, weight="bold"),
                    text_color=PALETTE["text_secondary"],
                ).pack(side="left", padx=(0, 6))

                self._quick_status_var = ctk.StringVar(value=anime.status.value)
                ctk.CTkOptionMenu(
                    quick_row,
                    values=AnimeStatus.values(),
                    variable=self._quick_status_var,
                    command=lambda _v: self._apply_quick_status_rating(aid),
                    width=118,
                    height=28,
                    fg_color=PALETTE["bg_input"],
                    button_color=PALETTE["accent"],
                    button_hover_color=PALETTE["accent_hover"],
                    text_color=PALETTE["text_primary"],
                ).pack(side="left", padx=(0, 12))

                ctk.CTkLabel(
                    quick_row,
                    text="Score:",
                    font=ctk.CTkFont(size=12, weight="bold"),
                    text_color=PALETTE["text_secondary"],
                ).pack(side="left", padx=(0, 6))

                score_choices = ["Unrated", *[str(s) for s in range(10, 0, -1)]]
                initial_score = (
                    str(int(round(anime.personal_rating)))
                    if anime.personal_rating is not None and 1 <= round(anime.personal_rating) <= 10
                    else (f"{anime.personal_rating:g}" if anime.personal_rating is not None else "Unrated")
                )
                if initial_score not in score_choices:
                    score_choices.insert(1, initial_score)
                self._quick_score_var = ctk.StringVar(value=initial_score)
                ctk.CTkOptionMenu(
                    quick_row,
                    values=score_choices,
                    variable=self._quick_score_var,
                    command=lambda _v: self._apply_quick_status_rating(aid),
                    width=98,
                    height=28,
                    fg_color=PALETTE["bg_input"],
                    button_color=PALETTE["accent"],
                    button_hover_color=PALETTE["accent_hover"],
                    text_color=PALETTE["text_primary"],
                ).pack(side="left")

        # Personal Notes section
        ctk.CTkLabel(
            body,
            text="Personal Notes / Details",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=5, column=0, columnspan=2, sticky="ew", padx=16, pady=(4, 4))

        notes_text = anime.notes.strip() if anime.notes.strip() else "No personal notes recorded yet."
        notes_box = ctk.CTkTextbox(
            body,
            height=115,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=8,
            wrap="word",
        )
        notes_box.grid(row=6, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 10))
        notes_box.insert("1.0", notes_text)
        notes_box.configure(state="disabled")

        created_short = anime.created_at[:10] if anime.created_at else "N/A"
        updated_short = anime.updated_at[:10] if anime.updated_at else "N/A"
        ctk.CTkLabel(
            body,
            text=f"Added: {created_short}   •   Last Updated: {updated_short}",
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["text_muted"],
            anchor="w",
        ).grid(row=7, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 14))

        # Footer buttons
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 16))

        ctk.CTkButton(
            footer,
            text="Delete",
            width=84,
            height=36,
            corner_radius=10,
            fg_color="transparent",
            hover_color=PALETTE["danger_soft"],
            text_color=PALETTE["danger"],
            border_width=1,
            border_color=PALETTE["danger"],
            command=lambda: self._chain_action(lambda: on_delete(anime)),
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="Close",
            width=96,
            height=36,
            corner_radius=10,
            fg_color=PALETTE["bg_card"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            command=self.destroy,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            footer,
            text="Edit Entry",
            width=112,
            height=36,
            corner_radius=10,
            fg_color=PALETTE["accent"],
            hover_color=PALETTE["accent_hover"],
            font=ctk.CTkFont(size=13, weight="bold"),
            command=lambda: self._chain_action(lambda: on_edit(anime)),
        ).pack(side="right")

        self.bind("<Escape>", lambda _event: self.destroy())
        self.after(20, self.grab_set)

    def _sync_live_widgets(self, updated: Optional[Anime]) -> None:
        if updated is None or not self.winfo_exists():
            return
        self._anime = updated
        pct = f"{updated.progress_percent}%" if updated.progress_percent is not None else "Ongoing"
        self._progress_lbl.configure(text=f"Progress: {updated.episodes_display}  ({pct})")
        self._progress_bar.configure(progress_color=STATUS_COLORS[updated.status])
        self._progress_bar.set(updated.progress_ratio if updated.progress_ratio is not None else 0.45)
        if hasattr(self, "_fav_detail_btn"):
            self._fav_detail_btn.configure(
                text="♥ Unfavorite" if updated.is_favorite else "♡ Favorite",
                text_color=PALETTE["favorite_on"] if updated.is_favorite else PALETTE["text_secondary"],
            )
        if hasattr(self, "_quick_status_var"):
            self._quick_status_var.set(updated.status.value)
        if hasattr(self, "_quick_score_var"):
            score_txt = (
                str(int(round(updated.personal_rating)))
                if updated.personal_rating is not None and 1 <= round(updated.personal_rating) <= 10
                else (f"{updated.personal_rating:g}" if updated.personal_rating is not None else "Unrated")
            )
            self._quick_score_var.set(score_txt)
        is_manga = updated.media_type == MediaType.MANGA
        meta_lines: list[str] = []
        if updated.release_year is not None:
            meta_lines.append(f"Release Year: {updated.release_year}")
        rating_txt = f"★ {updated.personal_rating:.1f} / 10" if updated.personal_rating is not None else "Unrated"
        meta_lines.append(f"Personal Rating: {rating_txt}")
        rewatch_label = "Times Reread" if is_manga else "Times Rewatched"
        meta_lines.append(f"{rewatch_label}: {updated.rewatch_count}")
        if updated.start_date or updated.finish_date:
            meta_lines.append(f"Dates: {updated.start_date or '—'} → {updated.finish_date or '—'}")
        meta_lines.append(f"Favorite: {'Yes ♥' if updated.is_favorite else 'No'}")
        meta_lines.append(f"Genres: {', '.join(updated.genres_list) if updated.genres_list else 'None tagged'}")
        self._meta_detail_lbl.configure(text="\n".join(meta_lines))

    def _step_live(self, anime_id: int, delta: int) -> None:
        updated = self._on_increment(anime_id, delta)
        self._sync_live_widgets(updated)

    def _fav_live(self, anime_id: int) -> None:
        updated = self._on_toggle_favorite(anime_id)
        self._sync_live_widgets(updated)

    def _rewatch_live(self, anime_id: int) -> None:
        if self._on_rewatch is not None:
            updated = self._on_rewatch(anime_id, 1)
            self._sync_live_widgets(updated)

    def _apply_quick_status_rating(self, anime_id: int) -> None:
        if self._on_quick_update is None:
            return
        new_status = AnimeStatus(self._quick_status_var.get())
        raw_score = self._quick_score_var.get()
        new_rating = None if raw_score == "Unrated" else float(raw_score)
        updated = self._on_quick_update(anime_id, new_status, new_rating)
        self._sync_live_widgets(updated)

    def _chain_action(self, action: Callable[[], None]) -> None:
        self.destroy()
        action()


class CatalogDetailDialog(ctk.CTkToplevel):
    """Detailed view modal for an anime or manga from Discover / Recommendations."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        item: CatalogItem,
        existing_status: Optional[AnimeStatus],
        cover_image: Optional[ctk.CTkImage],
        on_quick_add: Callable[[CatalogItem, AnimeStatus], None],
        on_dismiss: Optional[Callable[[CatalogItem], None]] = None,
    ) -> None:
        super().__init__(master, fg_color=PALETTE["bg_window"])
        self._item = item
        self._on_quick_add = on_quick_add
        self._on_dismiss = on_dismiss

        self.title(item.title)
        self.minsize(580, 540)
        self.transient(master)
        _center_toplevel(self, master, 660, 600)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        body = ctk.CTkScrollableFrame(
            self,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        body.grid(row=0, column=0, sticky="nsew", padx=16, pady=(16, 10))
        body.grid_columnconfigure(1, weight=1)

        display_cover = cover_image or load_cover_ctk_image("", item.title, size=(156, 222))
        ctk.CTkLabel(body, text="", image=display_cover).grid(
            row=0, column=0, rowspan=4, sticky="n", padx=(16, 18), pady=16
        )

        ctk.CTkLabel(
            body,
            text=item.title,
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=PALETTE["text_primary"],
            wraplength=380,
            justify="left",
            anchor="w",
        ).grid(row=0, column=1, sticky="ew", padx=(0, 16), pady=(16, 6))

        badges = ctk.CTkFrame(body, fg_color="transparent")
        badges.grid(row=1, column=1, sticky="ew", padx=(0, 16), pady=(0, 8))

        is_manga = item.media_type == MediaType.MANGA
        ctk.CTkLabel(
            badges,
            text=item.media_type.value,
            fg_color=("#CCFBF1", "#134E4A") if is_manga else PALETTE["accent_soft"],
            text_color=("#0F766E", "#5EEAD4") if is_manga else PALETTE["accent_text"],
            corner_radius=6,
            padx=8,
            pady=3,
            font=ctk.CTkFont(size=11, weight="bold"),
        ).pack(side="left", padx=(0, 6))

        is_airing = item.release_status in ("Currently Airing", "Publishing")
        ctk.CTkLabel(
            badges,
            text=item.release_status,
            fg_color=("#059669", "#10B981") if is_airing else ("#2563EB", "#3B82F6"),
            text_color="#FFFFFF",
            corner_radius=6,
            padx=8,
            pady=3,
            font=ctk.CTkFont(size=11, weight="bold"),
        ).pack(side="left", padx=(0, 6))

        if existing_status is not None:
            ctk.CTkLabel(
                badges,
                text=f"In Library: {existing_status.value}",
                fg_color=PALETTE["accent_soft"],
                text_color=PALETTE["accent_text"],
                corner_radius=6,
                padx=8,
                pady=3,
                font=ctk.CTkFont(size=11, weight="bold"),
            ).pack(side="left")

        details_lines: list[str] = []
        if item.rank is not None:
            details_lines.append(f"Rank: #{item.rank}")
        if item.format_type:
            details_lines.append(f"Format: {item.format_type}")
        if item.season:
            details_lines.append(f"Season / Year: {item.season}")
        elif item.release_year is not None:
            details_lines.append(f"Release Year: {item.release_year}")
        details_lines.append(f"Length: {item.episodes_label}")
        countdown = item.airing_countdown_label
        if countdown:
            details_lines.append(f"Next Episode: {countdown}")
        if item.community_score is not None:
            details_lines.append(f"Community Score: ★ {item.community_score:.1f} / 10")
        if item.studios_or_authors:
            label = "Author / Staff" if is_manga else "Studio / Creators"
            details_lines.append(f"{label}: {item.studios_or_authors}")
        if item.genres_text:
            details_lines.append(f"Genres: {item.genres_text}")
        if item.sources:
            details_lines.append(f"Catalog Sources: {', '.join(item.sources)}")
        if item.recommendation_reason:
            details_lines.append(f"Why Recommended: {item.recommendation_reason}")

        ctk.CTkLabel(
            body,
            text="\n".join(details_lines),
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_secondary"],
            justify="left",
            anchor="w",
            wraplength=400,
        ).grid(row=2, column=1, sticky="ew", padx=(0, 16), pady=(0, 12))

        ctk.CTkLabel(
            body,
            text="Synopsis",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        ).grid(row=4, column=0, columnspan=2, sticky="ew", padx=16, pady=(6, 4))

        full_syn = (
            item.full_synopsis
            or item.synopsis
            or "Synopsis is not yet listed by the catalog providers."
        )
        syn_box = ctk.CTkTextbox(
            body,
            height=175,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=8,
            wrap="word",
        )
        syn_box.grid(row=5, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 16))
        syn_box.insert("1.0", full_syn)
        syn_box.configure(state="disabled")

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 16))

        planned_label = (
            ("Want to Read" if is_manga else "Want to Watch")
            if self._on_dismiss is not None
            else ("Next to Read" if is_manga else "Next to Watch")
        )
        options = (
            [(planned_label, AnimeStatus.PLANNED), ("Reading", AnimeStatus.WATCHING), ("Read", AnimeStatus.COMPLETED)]
            if is_manga
            else [(planned_label, AnimeStatus.PLANNED), ("Watching", AnimeStatus.WATCHING), ("Watched", AnimeStatus.COMPLETED)]
        )
        for label, status in options:
            is_sel = existing_status == status
            ctk.CTkButton(
                footer,
                text=f"{'✓ ' if is_sel else '+ '}{label}",
                width=0,
                height=36,
                corner_radius=10,
                fg_color=STATUS_COLORS[status] if is_sel else PALETTE["accent"],
                hover_color=PALETTE["accent_hover"],
                font=ctk.CTkFont(size=12, weight="bold"),
                command=lambda s=status: self._add_and_close(s),
            ).pack(side="left", padx=(0, 6))

        if self._on_dismiss is not None:
            ctk.CTkButton(
                footer,
                text="✕ Not Interested",
                width=0,
                height=36,
                corner_radius=10,
                fg_color="transparent",
                hover_color=PALETTE["danger_soft"],
                text_color=PALETTE["danger"],
                border_width=1,
                border_color=PALETTE["danger"],
                font=ctk.CTkFont(size=12, weight="bold"),
                command=self._dismiss_and_close,
            ).pack(side="left", padx=(4, 0))

        ctk.CTkButton(
            footer,
            text="Close",
            width=82,
            height=36,
            corner_radius=10,
            fg_color=PALETTE["bg_card"],
            hover_color=PALETTE["nav_hover"],
            text_color=PALETTE["text_primary"],
            border_width=1,
            border_color=PALETTE["border"],
            command=self.destroy,
        ).pack(side="right")

        self.bind("<Escape>", lambda _event: self.destroy())
        self.after(20, self.grab_set)

    def _add_and_close(self, status: AnimeStatus) -> None:
        self._on_quick_add(self._item, status)
        self.destroy()

    def _dismiss_and_close(self) -> None:
        if self._on_dismiss is not None:
            self._on_dismiss(self._item)
        self.destroy()
