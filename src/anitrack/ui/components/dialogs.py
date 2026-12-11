"""Modal dialogs for adding/editing anime entries and confirming deletions."""

from __future__ import annotations

from tkinter import filedialog
from typing import Any, Callable, Optional

import customtkinter as ctk

from anitrack.models import Anime, AnimeStatus, MediaType, ValidationError
from anitrack.ui.theme import PALETTE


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

        # Cover image picker
        self._add_label(container, "Cover Image Path (optional)", row=14, col=0, colspan=2)
        cover_row = ctk.CTkFrame(container, fg_color="transparent")
        cover_row.grid(row=15, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 10))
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
        self._add_label(container, "Personal Notes", row=16, col=0, colspan=2)
        self._notes_box = ctk.CTkTextbox(
            container,
            height=96,
            fg_color=PALETTE["bg_input"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=8,
            wrap="word",
        )
        self._notes_box.grid(row=17, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 12))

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
