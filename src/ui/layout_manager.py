"""
layout_manager.py — Multi-image layout management for TkImage Studio v2.0.

Controls how slots are displayed:
  SINGLE   — standard single ImageViewer for the active slot.
  2x1      — two columns, one row.
  2x2      — two columns, two rows.
  3x2      — three columns, two rows.
  COMPARE  — two slots side-by-side with sync-zoom / diff controls.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional
from PIL import Image, ImageChops, ImageTk

from src.utils.constants import (
    COLOR_PALETTE,
    FONT_SMALL, FONT_BOLD,
    LAYOUT_SINGLE, LAYOUT_2X1, LAYOUT_2X2, LAYOUT_3X2, LAYOUT_COMPARE,
)
from src.utils.helpers import short_name


# Mapping layout mode → (cols, rows)
_LAYOUT_GRID: dict[str, tuple[int, int]] = {
    LAYOUT_SINGLE:  (1, 1),
    LAYOUT_2X1:     (2, 1),
    LAYOUT_2X2:     (2, 2),
    LAYOUT_3X2:     (3, 2),
    LAYOUT_COMPARE: (2, 1),
}


class _SlotFrame(tk.Frame):
    """Mini slot preview for grid/compare layouts.

    Shows: slot number badge, image, filename label, modified badge,
    quick-close button, active border highlight.
    """

    _THUMB_MIN = 60     # minimum thumbnail dimension

    def __init__(
        self,
        master: tk.Widget,
        slot,               # ImageSlot
        is_active: bool,
        callbacks: dict[str, Callable],
        color_palette: dict,
    ) -> None:
        self._cp = color_palette
        border_color = (
            self._cp.get("slot_active", "#7c6af7")
            if is_active
            else self._cp["bg_medium"]
        )
        super().__init__(
            master,
            bg=self._cp["bg_medium"],
            highlightthickness=2,
            highlightbackground=border_color,
            cursor="hand2",
        )
        self._slot  = slot
        self._cb    = callbacks
        self._tk_img: Optional[ImageTk.PhotoImage] = None
        self._build(is_active)

    def _build(self, is_active: bool) -> None:
        sid = self._slot.slot_id

        # ── header ────────────────────────────────────────────────────
        header = tk.Frame(self, bg=self._cp["bg_light"])
        header.pack(side="top", fill="x")

        badge_bg = (
            self._cp.get("slot_active", "#7c6af7") if is_active
            else self._cp["bg_panel"]
        )
        tk.Label(
            header,
            text=f" S{sid} ",
            bg=badge_bg,
            fg=self._cp["text_primary"],
            font=FONT_BOLD,
        ).pack(side="left")

        name_text = short_name(self._slot.path, 18)
        if self._slot.is_modified:
            name_text += "  ●"
        tk.Label(
            header,
            text=name_text,
            bg=self._cp["bg_light"],
            fg=self._cp.get("slot_modified") if self._slot.is_modified else self._cp["text_secondary"],
            font=FONT_SMALL,
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        tk.Button(
            header,
            text="×",
            bg=self._cp["bg_light"],
            fg=self._cp["text_muted"],
            activebackground=self._cp["error"],
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 9),
            command=lambda s=sid: (self._cb.get("close_slot") or (lambda x: None))(s),
        ).pack(side="right")

        # ── image canvas ──────────────────────────────────────────────
        self._canvas = tk.Canvas(
            self,
            bg=self._cp["canvas_bg"],
            highlightthickness=0,
        )
        self._canvas.pack(fill="both", expand=True)
        self._canvas.bind("<Configure>", self._on_resize)
        self._canvas.bind("<Button-1>",
                          lambda e, s=sid: (self._cb.get("set_active_slot") or (lambda x: None))(s))

        # draw immediately if image available
        if self._slot.pil_image is not None:
            self.after(50, self._draw)

    def _on_resize(self, _event: tk.Event) -> None:
        self._draw()

    def _draw(self) -> None:
        """Render the slot image scaled to fit the canvas."""
        if self._slot.pil_image is None:
            return
        cw = self._canvas.winfo_width()
        ch = self._canvas.winfo_height()
        if cw < 10 or ch < 10:
            return
        img = self._slot.pil_image.copy()
        img.thumbnail((cw, ch), Image.LANCZOS)
        self._tk_img = ImageTk.PhotoImage(img)
        self._canvas.delete("all")
        x = cw // 2
        y = ch // 2
        self._canvas.create_image(x, y, image=self._tk_img, anchor="center")

    def update_palette(self, cp: dict) -> None:
        self._cp = cp


class LayoutManager(tk.Frame):
    """Container that switches between single and multi-slot views.

    In SINGLE mode the frame is hidden (caller shows ImageViewer directly).
    In grid / compare modes this frame takes over the viewer area and shows
    all relevant SlotFrames.

    Parameters
    ----------
    master : tk.Widget
        Parent widget (the content_frame of MainWindow).
    callbacks : dict[str, Callable]
        Must include: 'set_active_slot', 'close_slot', 'duplicate_slot'.
    color_palette : dict | None
        Override for theme switching.
    """

    def __init__(
        self,
        master: tk.Widget,
        callbacks: dict[str, Callable],
        color_palette: Optional[dict] = None,
    ) -> None:
        self._cp = color_palette or COLOR_PALETTE
        super().__init__(master, bg=self._cp["bg_dark"])
        self._cb   = callbacks
        self._mode: str = LAYOUT_SINGLE
        self._slot_frames: list[_SlotFrame] = []

        # Compare-mode state
        self._compare_sync  = False
        self._compare_frame: Optional[tk.Frame] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_layout(
        self,
        mode: str,
        slots: list,        # list[ImageSlot]
        active_slot_id: int,
    ) -> None:
        """Rebuild the grid for *mode* using *slots*."""
        self._mode = mode
        self._rebuild(slots, active_slot_id)

    def refresh(
        self,
        slots: list,
        active_slot_id: int,
    ) -> None:
        """Refresh the current layout view with updated slot data."""
        if self._mode != LAYOUT_SINGLE:
            self._rebuild(slots, active_slot_id)

    def update_palette(self, palette: dict) -> None:
        """Switch color palette and repaint."""
        self._cp = palette
        self.configure(bg=palette["bg_dark"])
        for sf in self._slot_frames:
            sf.update_palette(palette)

    # ------------------------------------------------------------------
    # Private: rebuild
    # ------------------------------------------------------------------

    def _rebuild(
        self,
        slots: list,
        active_slot_id: int,
    ) -> None:
        """Tear down and rebuild all slot frames for the current mode."""
        for child in self.winfo_children():
            child.destroy()
        self._slot_frames = []
        self._compare_frame = None

        if not slots or self._mode == LAYOUT_SINGLE:
            return

        if self._mode == LAYOUT_COMPARE:
            self._build_compare(slots[:2], active_slot_id)
        else:
            self._build_grid(slots, active_slot_id)

    def _build_grid(self, slots: list, active_slot_id: int) -> None:
        cols, rows = _LAYOUT_GRID.get(self._mode, (2, 2))
        shown = slots[: cols * rows]

        for r in range(rows):
            self.rowconfigure(r, weight=1, minsize=120)
        for c in range(cols):
            self.columnconfigure(c, weight=1, minsize=120)

        for idx, slot in enumerate(shown):
            row = idx // cols
            col = idx % cols
            sf = _SlotFrame(
                self,
                slot,
                slot.slot_id == active_slot_id,
                self._cb,
                self._cp,
            )
            sf.grid(row=row, column=col, sticky="nsew", padx=2, pady=2)
            self._slot_frames.append(sf)

    def _build_compare(self, slots: list, active_slot_id: int) -> None:
        """Build a two-panel compare view with sync / diff controls."""
        self.rowconfigure(0, weight=0)
        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)

        # ── toolbar ────────────────────────────────────────────────────
        ctrl = tk.Frame(self, bg=self._cp["bg_light"], height=32)
        ctrl.grid(row=0, column=0, columnspan=2, sticky="ew", padx=0, pady=0)
        ctrl.pack_propagate(False)

        tk.Label(
            ctrl,
            text="Mode Comparaison",
            bg=self._cp["bg_light"],
            fg=self._cp["text_secondary"],
            font=FONT_BOLD,
        ).pack(side="left", padx=8)

        tk.Button(
            ctrl,
            text="⇄ Swap",
            bg=self._cp["bg_medium"],
            fg=self._cp["text_primary"],
            relief="flat",
            command=lambda: self._swap_compare(slots),
            cursor="hand2",
        ).pack(side="left", padx=4)

        self._diff_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            ctrl,
            text="Diff",
            variable=self._diff_var,
            bg=self._cp["bg_light"],
            fg=self._cp["text_primary"],
            selectcolor=self._cp["bg_dark"],
            command=self._on_diff_toggle,
        ).pack(side="left", padx=4)

        self._sync_var = tk.BooleanVar(value=self._compare_sync)
        tk.Checkbutton(
            ctrl,
            text="Sync zoom",
            variable=self._sync_var,
            bg=self._cp["bg_light"],
            fg=self._cp["text_primary"],
            selectcolor=self._cp["bg_dark"],
            command=lambda: setattr(self, "_compare_sync", self._sync_var.get()),
        ).pack(side="left", padx=4)

        # ── panels ─────────────────────────────────────────────────────
        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)

        self._diff_canvas: Optional[tk.Canvas] = None
        self._compare_slot_frames: list[_SlotFrame] = []

        for idx, slot in enumerate(slots[:2]):
            sf = _SlotFrame(
                self,
                slot,
                slot.slot_id == active_slot_id,
                self._cb,
                self._cp,
            )
            sf.grid(row=1, column=idx, sticky="nsew", padx=2, pady=2)
            self._slot_frames.append(sf)
            self._compare_slot_frames.append(sf)

        self._compare_slots = list(slots[:2])

    def _swap_compare(self, slots: list) -> None:
        """Swap panels in compare mode."""
        if len(slots) >= 2:
            slots[0], slots[1] = slots[1], slots[0]
            self._build_compare(slots, -1)

    def _on_diff_toggle(self) -> None:
        """Show pixel difference between compare slots when Diff is on."""
        show_diff = self._diff_var.get()
        if len(self._compare_slots) < 2:
            return
        s0 = self._compare_slots[0].pil_image
        s1 = self._compare_slots[1].pil_image
        if s0 is None or s1 is None:
            return
        if not show_diff:
            return
        # Resize s1 to s0 size for diff
        s1r = s1.resize(s0.size, Image.LANCZOS)
        diff = ImageChops.difference(
            s0.convert("RGB"), s1r.convert("RGB")
        )
        # Show diff in a popup
        diff_win = tk.Toplevel(self)
        diff_win.title("Image Difference")
        diff_win.configure(bg=self._cp["bg_dark"])
        tk_diff = ImageTk.PhotoImage(diff)
        lbl = tk.Label(diff_win, image=tk_diff, bg=self._cp["bg_dark"])
        lbl.image = tk_diff
        lbl.pack(padx=8, pady=8)
