"""Reusable KPI summary card component."""

from __future__ import annotations

from typing import Callable, Optional

import customtkinter as ctk

from anitrack.ui.theme import PALETTE


class StatCard(ctk.CTkFrame):
    """Displays a single metric value with title, optional subtitle, and accent bar."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        *,
        title: str,
        value: str = "0",
        subtitle: str = "",
        accent_color: tuple[str, str] | str = PALETTE["accent"],
        on_click: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(
            master,
            fg_color=PALETTE["bg_card"],
            border_color=PALETTE["border"],
            border_width=1,
            corner_radius=14,
        )
        self._on_click = on_click
        self.grid_columnconfigure(0, weight=1)

        # Top accent stripe
        stripe = ctk.CTkFrame(
            self,
            height=4,
            fg_color=accent_color,
            corner_radius=2,
        )
        stripe.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 8))

        self._title_label = ctk.CTkLabel(
            self,
            text=title,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=PALETTE["text_secondary"],
            anchor="w",
        )
        self._title_label.grid(row=1, column=0, sticky="ew", padx=16)

        self._value_label = ctk.CTkLabel(
            self,
            text=value,
            font=ctk.CTkFont(size=28, weight="bold"),
            text_color=PALETTE["text_primary"],
            anchor="w",
        )
        self._value_label.grid(row=2, column=0, sticky="ew", padx=16, pady=(2, 2))

        self._subtitle_label = ctk.CTkLabel(
            self,
            text=subtitle,
            font=ctk.CTkFont(size=11),
            text_color=PALETTE["text_muted"],
            anchor="w",
        )
        self._subtitle_label.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 12))

        if on_click is not None:
            self.configure(cursor="hand2")
            for widget in (self, stripe, self._title_label, self._value_label, self._subtitle_label):
                widget.bind("<Button-1>", lambda _event: self._handle_click())

    def _handle_click(self) -> None:
        if self._on_click is not None:
            self._on_click()

    def update_data(self, *, value: str, subtitle: str | None = None) -> None:
        """Update displayed metric text without recreating the card."""
        self._value_label.configure(text=value)
        if subtitle is not None:
            self._subtitle_label.configure(text=subtitle)
