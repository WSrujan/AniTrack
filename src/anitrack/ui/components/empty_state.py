"""Helpful empty-state placeholder widget."""

from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from anitrack.ui.theme import PALETTE


class EmptyState(ctk.CTkFrame):
    """Centered empty-state card with message and optional action buttons."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        title: str,
        message: str,
        primary_text: Optional[str] = None,
        on_primary: Optional[Callable[[], None]] = None,
        secondary_text: Optional[str] = None,
        on_secondary: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=16,
        )
        self.grid_columnconfigure(0, weight=1)

        badge = ctk.CTkLabel(
            self,
            text="✦",
            width=48,
            height=48,
            corner_radius=24,
            fg_color=PALETTE["accent_soft"],
            text_color=PALETTE["accent_text"],
            font=ctk.CTkFont(size=22, weight="bold"),
        )
        badge.grid(row=0, column=0, pady=(28, 12))

        ctk.CTkLabel(
            self,
            text=title,
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=PALETTE["text_primary"],
        ).grid(row=1, column=0, padx=24)

        ctk.CTkLabel(
            self,
            text=message,
            font=ctk.CTkFont(size=13),
            text_color=PALETTE["text_secondary"],
            wraplength=420,
            justify="center",
        ).grid(row=2, column=0, padx=24, pady=(6, 18))

        if primary_text or secondary_text:
            btn_row = ctk.CTkFrame(self, fg_color="transparent")
            btn_row.grid(row=3, column=0, pady=(0, 28))

            if primary_text and on_primary:
                ctk.CTkButton(
                    btn_row,
                    text=primary_text,
                    command=on_primary,
                    fg_color=PALETTE["accent"],
                    hover_color=PALETTE["accent_hover"],
                    height=36,
                    corner_radius=10,
                    font=ctk.CTkFont(size=13, weight="bold"),
                ).pack(side="left", padx=6)

            if secondary_text and on_secondary:
                ctk.CTkButton(
                    btn_row,
                    text=secondary_text,
                    command=on_secondary,
                    fg_color=PALETTE["bg_card_alt"],
                    hover_color=PALETTE["nav_hover"],
                    text_color=PALETTE["text_primary"],
                    border_width=1,
                    border_color=PALETTE["border"],
                    height=36,
                    corner_radius=10,
                    font=ctk.CTkFont(size=13),
                ).pack(side="left", padx=6)
        else:
            ctk.CTkFrame(self, height=16, fg_color="transparent").grid(row=3, column=0)
