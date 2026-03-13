"""
status_panel.py — Bottom status bar for TkImage Studio v2.0.

New in v2.0:
  • Taller panel (60 px) with two rows.
  • Row 1: filename, dimensions, mode, class, note, path, session counter.
  • Row 2: inline histogram canvas (128×28 px), dominant-color swatch,
           R / G / B per-channel mean bars.
"""

from __future__ import annotations

import tkinter as tk
from typing import Optional

from src.utils.constants import COLOR_PALETTE, FONT_SMALL


class StatusPanel(tk.Frame):
    """Horizontal bar at the bottom of the window showing image metadata."""

    _HEIGHT = 60
    _HIST_W = 128
    _HIST_H = 28
    _BAR_W  = 60
    _BAR_H  = 10
    _SWATCH = 18

    def __init__(
        self,
        master: tk.Widget,
        color_palette: Optional[dict] = None,
    ) -> None:
        self._cp = color_palette or COLOR_PALETTE
        super().__init__(
            master,
            bg=self._cp["status_bg"],
            height=self._HEIGHT,
            relief="flat",
        )
        self.pack_propagate(False)
        self._vars: dict[str, tk.StringVar] = {}
        self._hist_data: list[int] = []
        self._dominant: tuple[int, int, int] | None = None
        self._build()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        # ── Row 1: text labels ─────────────────────────────────────────
        row1 = tk.Frame(self, bg=self._cp["status_bg"])
        row1.pack(side="top", fill="x", padx=4, pady=(3, 0))

        fields = [
            ("filename",   "Fichier : —"),
            ("dimensions", "Dim : —"),
            ("mode",       "Mode : —"),
            ("cls",        "Classe : —"),
            ("note",       "Note : —"),
            ("filepath",   "Chemin : —"),
        ]
        sep_color = self._cp["border"]

        for i, (key, default_text) in enumerate(fields):
            var = tk.StringVar(value=default_text)
            self._vars[key] = var
            tk.Label(
                row1,
                textvariable=var,
                bg=self._cp["status_bg"],
                fg=self._cp["text_secondary"],
                font=FONT_SMALL,
                anchor="w",
                padx=6,
            ).pack(side="left")
            if i < len(fields) - 1:
                tk.Frame(row1, bg=sep_color, width=1, height=14).pack(
                    side="left", pady=2
                )

        # Session counter (right side of row 1)
        self._session_var = tk.StringVar(value="")
        tk.Label(
            row1,
            textvariable=self._session_var,
            bg=self._cp["status_bg"],
            fg=self._cp["text_muted"],
            font=FONT_SMALL,
            anchor="e",
            padx=6,
        ).pack(side="right")

        # Pixel hover indicator (right side, before session counter)
        self._pixel_var = tk.StringVar(value="")
        self._pixel_lbl = tk.Label(
            row1,
            textvariable=self._pixel_var,
            bg=self._cp["status_bg"],
            fg=self._cp["text_muted"],
            font=("Courier New", 9),
            anchor="e",
            padx=6,
        )
        self._pixel_lbl.pack(side="right")
        self._pixel_swatch = tk.Canvas(
            row1, width=14, height=14,
            bg=self._cp["status_bg"],
            highlightthickness=1,
            highlightbackground=self._cp["border"],
        )
        self._pixel_swatch.pack(side="right", padx=(0, 2))

        # ── Row 2: visual stats ────────────────────────────────────────
        row2 = tk.Frame(self, bg=self._cp["status_bg"])
        row2.pack(side="top", fill="x", padx=4, pady=(2, 2))

        # Histogram canvas
        tk.Label(
            row2, text="Hist:",
            bg=self._cp["status_bg"],
            fg=self._cp["text_muted"],
            font=("Segoe UI", 7),
        ).pack(side="left", padx=(6, 1))

        self._hist_canvas = tk.Canvas(
            row2,
            width=self._HIST_W,
            height=self._HIST_H,
            bg=self._cp["canvas_bg"],
            highlightthickness=1,
            highlightbackground=self._cp["border"],
        )
        self._hist_canvas.pack(side="left", padx=(0, 8))

        # Dominant color swatch
        tk.Label(
            row2, text="Couleur dom.:",
            bg=self._cp["status_bg"],
            fg=self._cp["text_muted"],
            font=("Segoe UI", 7),
        ).pack(side="left", padx=(0, 2))

        self._swatch_canvas = tk.Canvas(
            row2,
            width=self._SWATCH,
            height=self._SWATCH,
            bg="#888888",
            highlightthickness=1,
            highlightbackground=self._cp["border"],
        )
        self._swatch_canvas.pack(side="left", padx=(0, 10))

        # R / G / B bars
        self._channel_canvases: dict[str, tk.Canvas] = {}
        for ch, color in (("R", self._cp["histbar_r"]),
                          ("G", self._cp["histbar_g"]),
                          ("B", self._cp["histbar_b"])):
            tk.Label(
                row2, text=ch + ":",
                bg=self._cp["status_bg"],
                fg=color,
                font=("Segoe UI", 7, "bold"),
            ).pack(side="left", padx=(4, 1))
            cv = tk.Canvas(
                row2,
                width=self._BAR_W,
                height=self._BAR_H,
                bg=self._cp["bg_dark"],
                highlightthickness=0,
            )
            cv.pack(side="left", padx=(0, 4))
            self._channel_canvases[ch] = cv

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(self, stats: dict) -> None:
        """Refresh all labels from a stats dict produced by StatsManager."""
        if "filename" in stats:
            self._vars["filename"].set(f"Fichier : {stats['filename']}")
        if "width" in stats and "height" in stats:
            self._vars["dimensions"].set(
                f"Dim : {stats['width']} × {stats['height']}"
            )
        if "mode" in stats:
            self._vars["mode"].set(f"Mode : {stats['mode']}")
        if "class_name" in stats:
            self._vars["cls"].set(f"Classe : {stats['class_name'] or '—'}")
        if "note" in stats:
            note = stats.get("note") or "—"
            self._vars["note"].set(f"Note : {note}")
        if "filepath" in stats:
            from src.utils.helpers import truncate_path
            self._vars["filepath"].set(
                f"Chemin : {truncate_path(stats['filepath'], 50)}"
            )
        # Visual row-2 updates
        if "histogram" in stats:
            self.update_histogram(
                stats["histogram"],
                stats.get("dominant_color"),
            )
        if all(k in stats for k in ("mean_r", "mean_g", "mean_b")):
            self.update_channel_bars(
                stats["mean_r"], stats["mean_g"], stats["mean_b"]
            )

    def update_histogram(
        self,
        histogram: list[int],
        dominant_color: tuple[int, int, int] | None = None,
    ) -> None:
        """Draw a normalised histogram on the histogram canvas."""
        self._hist_data = histogram
        self._dominant  = dominant_color
        cv = self._hist_canvas
        cv.delete("all")
        if not histogram:
            return

        w = self._HIST_W
        h = self._HIST_H
        max_val = max(histogram) or 1
        # Down-sample 256 → w bars
        n = len(histogram)
        bar_w = max(1, w // n)
        scale = n / w
        bar_color = self._cp.get("histbar_gray", "#a6adc8")

        for px in range(w):
            idx = int(px * scale)
            if idx >= n:
                break
            count = histogram[idx]
            bar_h = int((count / max_val) * h)
            if bar_h > 0:
                cv.create_rectangle(
                    px, h - bar_h, px + 1, h,
                    fill=bar_color, outline="",
                )

        # Update dominant color swatch
        if dominant_color:
            hex_color = "#{:02x}{:02x}{:02x}".format(*dominant_color)
            self._swatch_canvas.configure(bg=hex_color)

    def update_channel_bars(
        self,
        mean_r: float,
        mean_g: float,
        mean_b: float,
    ) -> None:
        """Draw filled progress bars showing per-channel means (0-255)."""
        for ch, mean, color in (
            ("R", mean_r, self._cp["histbar_r"]),
            ("G", mean_g, self._cp["histbar_g"]),
            ("B", mean_b, self._cp["histbar_b"]),
        ):
            cv = self._channel_canvases.get(ch)
            if cv is None:
                continue
            cv.delete("all")
            filled = int((mean / 255.0) * self._BAR_W)
            if filled > 0:
                cv.create_rectangle(0, 0, filled, self._BAR_H, fill=color, outline="")

    def update_session_counter(self, current: int, total: int) -> None:
        """Show e.g. '3 / 12' on the right side of the status bar row 1."""
        if total > 0:
            self._session_var.set(f"{current} / {total}")
        else:
            self._session_var.set("")

    def clear(self) -> None:
        """Reset all labels to their default '—' state."""
        self._vars["filename"].set("Fichier : —")
        self._vars["dimensions"].set("Dim : —")
        self._vars["mode"].set("Mode : —")
        self._vars["cls"].set("Classe : —")
        self._vars["note"].set("Note : —")
        self._vars["filepath"].set("Chemin : —")
        self._session_var.set("")
        self._pixel_var.set("")
        self._pixel_swatch.configure(bg=self._cp["status_bg"])
        self._hist_canvas.delete("all")
        self._swatch_canvas.configure(bg=self._cp["bg_dark"])
        for cv in self._channel_canvases.values():
            cv.delete("all")

    def update_pixel(self, x: int, y: int, rgb: tuple) -> None:
        """Display pixel coordinates and RGB value in the status bar."""
        r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
        self._pixel_var.set(f"  x={x}  y={y}   R={r}  G={g}  B={b}")
        hex_color = f"#{r:02x}{g:02x}{b:02x}"
        self._pixel_swatch.configure(bg=hex_color)

    def update_palette(self, palette: dict) -> None:
        """Swap color palette and repaint static elements."""
        self._cp = palette
        self.configure(bg=palette["status_bg"])
        # Redraw histogram with new colors if data exists
        if self._hist_data:
            self.update_histogram(self._hist_data, self._dominant)
