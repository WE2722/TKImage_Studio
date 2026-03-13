"""
left_toolbar.py — Vertical icon toolbar for TkImage Studio v2.0.
Adds multi-image slot section, layout-mode buttons, color picker, and
split-image tool on top of the original toolbar buttons.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable


# ── Tooltip helper ─────────────────────────────────────────────────────────────

class _Tooltip:
    """Light-weight tooltip shown next to the widget on mouse hover."""

    DELAY_MS: int = 500

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self._widget  = widget
        self._text    = text
        self._tip: tk.Toplevel | None = None
        self._after_id: str | None    = None
        widget.bind("<Enter>",  self._on_enter, add="+")
        widget.bind("<Leave>",  self._on_leave, add="+")
        widget.bind("<Button>", self._on_leave, add="+")

    def _on_enter(self, _event: tk.Event) -> None:
        self._after_id = self._widget.after(self.DELAY_MS, self._show)

    def _on_leave(self, _event: tk.Event) -> None:
        if self._after_id:
            self._widget.after_cancel(self._after_id)
            self._after_id = None
        self._hide()

    def _show(self) -> None:
        if self._tip:
            return
        x = self._widget.winfo_rootx() + self._widget.winfo_width() + 4
        y = self._widget.winfo_rooty() + 4
        self._tip = tk.Toplevel(self._widget)
        self._tip.wm_overrideredirect(True)
        self._tip.wm_geometry(f"+{x}+{y}")
        tk.Label(
            self._tip,
            text=self._text,
            background="#ffffe0",
            relief="solid",
            borderwidth=1,
            font=("Segoe UI", 9),
            padx=4,
            pady=2,
        ).pack()

    def _hide(self) -> None:
        if self._tip:
            self._tip.destroy()
            self._tip = None


# ── LeftToolbar ────────────────────────────────────────────────────────────────

class LeftToolbar(tk.Frame):
    """Vertical stack of tool buttons placed in column 0 of the root grid.

    The toolbar is divided into labelled sections:
      • Navigation / file
      • Edit / undo
      • View tools
      • Filters (quick-access)
      • Multi-image (new in v2.0)
      • Misc
    """

    # (icon_text, callback_key, tooltip_text)
    _SECTIONS: list[tuple[str, list[tuple[str, str, str]]]] = [
        ("Fichier", [
            ("📂",  "open_image",         "Ouvrir une image  (Ctrl+O)"),
            ("🗂",  "open_folder",        "Ouvrir un dossier  (Ctrl+Shift+O)"),
            ("💾",  "save",               "Enregistrer  (Ctrl+S)"),
        ]),
        ("Édition", [
            ("↩",  "undo",               "Annuler  (Ctrl+Z)"),
            ("↪",  "redo",               "Rétablir  (Ctrl+Y)"),
            ("⟳",  "reset_image",        "Réinitialiser l'image"),
        ]),
        ("Vue", [
            ("🔍+", "zoom_in",           "Zoom avant  (+)"),
            ("🔍-", "zoom_out",          "Zoom arrière  (-)"),
            ("⊡",  "fit",                "Ajuster à la fenêtre  (F)"),
            ("1:1", "original_size",     "Taille originale  (0)"),
        ]),
        ("Outils", [
            ("✂",  "crop_mode",          "Mode recadrage"),
            ("⊕",  "toggle_color_picker","Pipette couleur"),
            ("↻",  "rotate",             "Pivoter 90°"),
            ("⇔",  "resize",             "Redimensionner…"),
            ("🗜",  "compress",           "Compresser JPEG"),
            ("⧉",  "split_image",        "Découper en tuiles…"),
            ("✱",  "pointer_mode",       "Mode pointeur"),
        ]),
        ("Multi", [
            ("⊞",  "open_new_slot",      "Ouvrir dans un nouveau slot  (Ctrl+N)"),
            ("⊠",  "close_active_slot",  "Fermer le slot actif  (Ctrl+W)"),
            ("◀",  "prev_slot",          "Slot précédent  (Ctrl+Shift+Tab)"),
            ("▶",  "next_slot",          "Slot suivant  (Ctrl+Tab)"),
        ]),
        ("Affichage", [
            ("▣",  "layout_single",      "Vue simple (1 image)"),
            ("⊟",  "layout_2x1",         "Vue 2×1"),
            ("⊞",  "layout_2x2",         "Vue 2×2"),
            ("⊟",  "layout_3x2",         "Vue 3×2"),
            ("⊜",  "layout_compare",     "Comparaison côte-à-côte"),
            ("≡",  "toggle_batch_panel", "Panneau traitement par lot"),
        ]),
        ("Panneaux", [
            ("⚙",  "toggle_right_panel", "Panneau IA"),
            ("☰",  "toggle_metadata_panel", "Explorateur de métadonnées"),
        ]),
    ]

    def __init__(
        self,
        master: tk.Widget,
        callbacks: dict[str, Callable],
        color_palette: dict | None = None,
    ) -> None:
        from src.utils.constants import COLOR_PALETTE
        self._cp = color_palette or COLOR_PALETTE
        super().__init__(
            master,
            bg=self._cp["toolbar_bg"],
            width=62,
            relief="flat",
        )
        self.pack_propagate(False)
        self._callbacks = callbacks
        self._buttons: dict[str, tk.Button] = {}
        self._active_layout_key: str | None = None
        self._build()

    # ------------------------------------------------------------------
    def _build(self) -> None:
        for section_name, buttons in self._SECTIONS:
            self._add_separator(section_name)
            for icon, key, tooltip in buttons:
                self._add_button(icon, key, tooltip)

    def _add_separator(self, label: str) -> None:
        """Add a thin line with a small section label above it."""
        tk.Frame(self, bg=self._cp["border"], height=1).pack(
            fill="x", padx=4, pady=(6, 1)
        )
        tk.Label(
            self,
            text=label,
            bg=self._cp["toolbar_bg"],
            fg=self._cp["text_muted"],
            font=("Segoe UI", 7),
            anchor="center",
        ).pack(fill="x", padx=2)

    def _add_button(self, icon: str, key: str, tooltip: str) -> None:
        cb = self._callbacks.get(key, lambda *a, **kw: None)
        btn = tk.Button(
            self,
            text=icon,
            bg=self._cp["toolbar_bg"],
            fg=self._cp["text_primary"],
            activebackground=self._cp["bg_light"],
            activeforeground=self._cp["text_primary"],
            relief="flat",
            font=("Segoe UI Emoji", 13),
            cursor="hand2",
            command=cb,
            width=3,
            pady=4,
        )
        btn.pack(fill="x", padx=4, pady=1)
        _Tooltip(btn, tooltip)
        self._buttons[key] = btn

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update_callbacks(self, callbacks: dict[str, Callable]) -> None:
        """Replace the callback pointers on every button after full wiring."""
        self._callbacks = callbacks
        for key, btn in self._buttons.items():
            cb = callbacks.get(key, lambda *a, **kw: None)
            btn.configure(command=cb)

    def set_layout_active(self, layout_key: str) -> None:
        """Visually highlight the active layout button; reset the previous one."""
        _layout_keys = {
            "layout_single", "layout_2x1", "layout_2x2", "layout_3x2", "layout_compare"
        }
        for k in _layout_keys:
            btn = self._buttons.get(k)
            if btn:
                bg = (
                    self._cp["accent"] if k == layout_key
                    else self._cp["toolbar_bg"]
                )
                btn.configure(bg=bg)
        self._active_layout_key = layout_key

    def set_tool_active(self, tool_key: str, active: bool) -> None:
        """Highlight/un-highlight a toggle tool button (e.g. crop_mode)."""
        btn = self._buttons.get(tool_key)
        if btn:
            bg = self._cp["accent"] if active else self._cp["toolbar_bg"]
            btn.configure(bg=bg)

    def update_palette(self, palette: dict) -> None:
        """Swap the color palette and repaint all buttons."""
        self._cp = palette
        self.configure(bg=palette["toolbar_bg"])
        for btn in self._buttons.values():
            btn.configure(
                bg=palette["toolbar_bg"],
                fg=palette["text_primary"],
                activebackground=palette["bg_light"],
            )
