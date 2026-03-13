"""
slot_tabs.py — Horizontal tab bar showing all open image slots for TkImage Studio v2.0.
Each tab shows: thumbnail (24×24) + short filename + ● if modified.
Features: close button on each tab, active tab highlighted,
"+ New slot" button, overflow scroll arrows, right-click context menu.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from PIL import Image, ImageTk

from src.utils.constants import COLOR_PALETTE, FONT_SMALL, FONT_BOLD, SLOT_TABS_HEIGHT
from src.utils.helpers import short_name


class SlotTabs(tk.Frame):
    """Horizontal tab bar for switching between open image slots.

    Parameters
    ----------
    master : tk.Widget
        Parent widget.
    callbacks : dict[str, Callable]
        Must include: 'open_new_slot', 'close_slot', 'set_active_slot'.
    color_palette : dict | None
        Override default COLOR_PALETTE for theme support.
    """

    def __init__(
        self,
        master: tk.Widget,
        callbacks: dict[str, Callable],
        color_palette: Optional[dict] = None,
    ) -> None:
        self._cp = color_palette or COLOR_PALETTE
        super().__init__(
            master,
            bg=self._cp["tabs_bg"],
            height=SLOT_TABS_HEIGHT,
        )
        self.pack_propagate(False)
        self._cb    = callbacks
        self._tabs: dict[int, tk.Frame] = {}   # slot_id → tab frame
        self._active_slot_id: int = -1
        self._thumb_cache: dict[int, ImageTk.PhotoImage] = {}
        self._build()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        """Build the tab bar layout."""
        # Scroll left button
        self._btn_left = tk.Button(
            self,
            text="‹",
            bg=self._cp["tabs_bg"],
            fg=self._cp["text_secondary"],
            relief="flat",
            font=("Segoe UI", 12, "bold"),
            command=self._scroll_left,
            cursor="hand2",
            width=2,
        )
        self._btn_left.pack(side="left")

        # Scrollable canvas for tabs
        self._tabs_canvas = tk.Canvas(
            self,
            bg=self._cp["tabs_bg"],
            height=SLOT_TABS_HEIGHT,
            highlightthickness=0,
        )
        self._tabs_canvas.pack(side="left", fill="both", expand=True)

        self._tabs_frame = tk.Frame(
            self._tabs_canvas, bg=self._cp["tabs_bg"]
        )
        self._tabs_window_id = self._tabs_canvas.create_window(
            (0, 0), window=self._tabs_frame, anchor="nw"
        )
        self._tabs_frame.bind(
            "<Configure>",
            lambda e: self._tabs_canvas.configure(
                scrollregion=self._tabs_canvas.bbox("all")
            ),
        )

        # Scroll right button
        self._btn_right = tk.Button(
            self,
            text="›",
            bg=self._cp["tabs_bg"],
            fg=self._cp["text_secondary"],
            relief="flat",
            font=("Segoe UI", 12, "bold"),
            command=self._scroll_right,
            cursor="hand2",
            width=2,
        )
        self._btn_right.pack(side="left")

        # "+ New slot" button
        self._btn_new = tk.Button(
            self,
            text="＋",
            bg=self._cp["tabs_bg"],
            fg=self._cp["accent"],
            relief="flat",
            font=("Segoe UI", 11, "bold"),
            command=self._on_new_slot,
            cursor="hand2",
            width=3,
        )
        self._btn_new.pack(side="right", padx=(0, 4))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def refresh(
        self,
        slots: list,                        # list[ImageSlot]
        active_slot_id: int,
        color_palette: Optional[dict] = None,
    ) -> None:
        """Rebuild all tabs from *slots*, highlighting *active_slot_id*."""
        if color_palette:
            self._cp = color_palette
        self._active_slot_id = active_slot_id

        # Destroy existing tabs
        for child in self._tabs_frame.winfo_children():
            child.destroy()
        self._tabs.clear()

        for slot in slots:
            self._add_tab(slot)

        self._tabs_frame.update_idletasks()

    def update_palette(self, palette: dict) -> None:
        """Swap color palette and refresh visual state."""
        self._cp = palette
        self.configure(bg=palette["tabs_bg"])

    # ------------------------------------------------------------------
    # Tab construction
    # ------------------------------------------------------------------

    def _add_tab(self, slot) -> None:  # slot: ImageSlot
        """Create a single tab widget for *slot*."""
        sid   = slot.slot_id
        is_active   = (sid == self._active_slot_id)
        is_modified = slot.is_modified

        bg_color = (
            self._cp["tab_active"] if is_active
            else self._cp["tab_normal"]
        )
        fg_color = self._cp["text_primary"] if is_active else self._cp["text_secondary"]

        tab_frame = tk.Frame(
            self._tabs_frame,
            bg=bg_color,
            relief="flat",
            borderwidth=0,
            cursor="hand2",
        )
        tab_frame.pack(side="left", padx=(0, 1), fill="y")

        # Thumbnail
        thumb_lbl = tk.Label(tab_frame, bg=bg_color, width=24, height=24)
        thumb_lbl.pack(side="left", padx=(4, 2), pady=2)
        self._load_tab_thumb(thumb_lbl, slot, bg_color)

        # Filename label
        name_text = short_name(slot.path, 16)
        if is_modified:
            name_text = "● " + name_text
        name_lbl = tk.Label(
            tab_frame,
            text=name_text,
            bg=bg_color,
            fg=fg_color if not is_modified else self._cp.get("tab_modified", "#f9e2af"),
            font=FONT_BOLD if is_active else FONT_SMALL,
            anchor="w",
        )
        name_lbl.pack(side="left", padx=(0, 2))

        # Close button
        close_btn = tk.Button(
            tab_frame,
            text="×",
            bg=bg_color,
            fg=self._cp["text_muted"],
            activebackground=self._cp["error"],
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 9),
            cursor="hand2",
            command=lambda s=sid: self._on_close_tab(s),
            padx=2, pady=0,
        )
        close_btn.pack(side="left", padx=(0, 3))

        # Bind click to select
        for widget in (tab_frame, thumb_lbl, name_lbl):
            widget.bind("<Button-1>",   lambda e, s=sid: self._on_tab_click(s))
            widget.bind("<Button-3>",   lambda e, s=sid: self._on_right_click(e, s))

        self._tabs[sid] = tab_frame

    def _load_tab_thumb(self, label: tk.Label, slot, bg: str) -> None:
        """Load and display a 24×24 thumbnail in *label*."""
        if slot.pil_image is None:
            return
        try:
            thumb = slot.pil_image.copy()
            thumb.thumbnail((24, 24), Image.LANCZOS)
            tk_img = ImageTk.PhotoImage(thumb)
            self._thumb_cache[slot.slot_id] = tk_img   # hold reference
            label.configure(image=tk_img)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------

    def _on_tab_click(self, slot_id: int) -> None:
        """Make *slot_id* the active slot."""
        cb = self._cb.get("set_active_slot")
        if cb:
            cb(slot_id)

    def _on_close_tab(self, slot_id: int) -> None:
        """Request closing *slot_id*."""
        cb = self._cb.get("close_slot")
        if cb:
            cb(slot_id)

    def _on_new_slot(self) -> None:
        """Request opening a new slot."""
        cb = self._cb.get("open_new_slot")
        if cb:
            cb()

    def _on_right_click(self, event: tk.Event, slot_id: int) -> None:
        """Show context menu on right-click."""
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(
            label="Fermer",
            command=lambda: self._on_close_tab(slot_id),
        )
        menu.add_command(
            label="Enregistrer",
            command=lambda: (self._cb.get("save") or (lambda: None))(),
        )
        menu.add_command(
            label="Dupliquer le slot",
            command=lambda: (self._cb.get("duplicate_slot") or (lambda i: None))(slot_id),
        )
        menu.add_separator()
        menu.add_command(
            label="Comparer (mode comparison)",
            command=lambda: (self._cb.get("layout_compare") or (lambda: None))(),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _scroll_left(self) -> None:
        """Scroll the tab bar left."""
        self._tabs_canvas.xview_scroll(-1, "units")

    def _scroll_right(self) -> None:
        """Scroll the tab bar right."""
        self._tabs_canvas.xview_scroll(1, "units")
