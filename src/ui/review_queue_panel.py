"""
review_queue_panel.py — Annotation review workflow panel for TkImage Studio.

Shows a scrollable list of pending/flagged annotations.
Each row has:
  • Thumbnail preview
  • Annotation summary (description, source, confidence)
  • Three action buttons: ✔ Accept  ✏ Edit  ✘ Reject

Opens as a Toplevel window from Tools → Review Studio.
"""

from __future__ import annotations

import logging
import os
import tkinter as tk
from tkinter import messagebox, simpledialog
from typing import Callable, Optional

from PIL import Image, ImageTk

from src.core.annotation_manager import (
    STATUS_ACCEPTED,
    STATUS_NEEDS_EDIT,
    STATUS_PENDING,
    STATUS_REJECTED,
    AnnotationManager,
)
from src.utils.constants import COLOR_PALETTE

logger = logging.getLogger(__name__)

_THUMB_SIZE = (72, 54)
_ROW_BG_ALT = "#252535"
_ROW_BG_NORM = "#1e1e2e"


class ReviewQueuePanel(tk.Toplevel):
    """Scrollable annotation review queue.

    Parameters
    ----------
    parent : Tk or Toplevel
    annotator : AnnotationManager
    image_dir : str — directory to look for image thumbnails
    on_goto_image : optional callback(filename:str) to jump to that image in the viewer
    color_palette : optional palette dict (defaults to COLOR_PALETTE)
    """

    def __init__(
        self,
        parent: tk.Misc,
        annotator: AnnotationManager,
        image_dir: str = "",
        on_goto_image: Optional[Callable[[str], None]] = None,
        color_palette: Optional[dict] = None,
    ) -> None:
        super().__init__(parent)
        self._annotator   = annotator
        self._image_dir   = image_dir
        self._goto_cb     = on_goto_image
        self._cp          = color_palette or COLOR_PALETTE
        self._thumb_cache: dict[str, Optional[ImageTk.PhotoImage]] = {}
        self._row_widgets: list[dict] = []  # for future bulk-actions

        self.title("File de révision des annotations")
        self.geometry("860x580")
        self.configure(bg=self._cp.get("bg_dark", "#1e1e2e"))
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.resizable(True, True)

        self._build()
        self.refresh()
        self._center(parent)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        cp = self._cp
        bg = cp.get("bg_dark", "#1e1e2e")
        fg = cp.get("text_primary", "#cdd6f4")

        # Top bar ─────────────────────────────────────────────────────
        top = tk.Frame(self, bg=bg)
        top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(top, text="File de révision", bg=bg, fg=fg,
                 font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Button(
            top, text="🔄 Actualiser", bg=cp.get("bg_medium", "#2a2a3e"),
            fg=fg, relief="flat", padx=8, command=self.refresh,
        ).pack(side="right", padx=4)
        tk.Button(
            top, text="✔✔ Tout accepter", bg=cp.get("success", "#a6e3a1"),
            fg="#1a1a2e", relief="flat", padx=8, command=self._accept_all,
        ).pack(side="right", padx=4)

        # Filter bar ──────────────────────────────────────────────────
        fbar = tk.Frame(self, bg=bg)
        fbar.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(fbar, text="Filtre :", bg=bg, fg=fg,
                 font=("Segoe UI", 9)).pack(side="left")
        self._filter_var = tk.StringVar(value="all")
        for label, val in [("Tous", "all"), ("En attente", STATUS_PENDING),
                            ("Refusés", STATUS_REJECTED), ("À corriger", STATUS_NEEDS_EDIT)]:
            tk.Radiobutton(
                fbar, text=label, variable=self._filter_var, value=val,
                bg=bg, fg=fg, selectcolor=cp.get("bg_medium", "#2a2a3e"),
                relief="flat", command=self.refresh,
            ).pack(side="left", padx=4)

        # Counter label ───────────────────────────────────────────────
        self._count_var = tk.StringVar(value="")
        tk.Label(self, textvariable=self._count_var, bg=bg,
                 fg=cp.get("text_secondary", "#a6adc8"),
                 font=("Segoe UI", 9)).pack(anchor="w", padx=12)

        # Scrollable list area ────────────────────────────────────────
        wrapper = tk.Frame(self, bg=bg)
        wrapper.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        canvas = tk.Canvas(wrapper, bg=bg, highlightthickness=0)
        vsb = tk.Scrollbar(wrapper, orient="vertical", command=canvas.yview,
                           bg=cp.get("bg_medium", "#2a2a3e"))
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self._inner = tk.Frame(canvas, bg=bg)
        self._inner_id = canvas.create_window((0, 0), window=self._inner, anchor="nw")
        self._canvas = canvas

        self._inner.bind("<Configure>", self._on_inner_configure)
        canvas.bind("<Configure>", self._on_canvas_configure)
        canvas.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 * (e.delta // 120), "units"))

    def _on_inner_configure(self, _event: tk.Event) -> None:
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self._canvas.itemconfigure(self._inner_id, width=event.width)

    # ------------------------------------------------------------------
    # Refresh / populate
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Rebuild row list from current annotation data."""
        for child in self._inner.winfo_children():
            child.destroy()
        self._row_widgets.clear()
        self._thumb_cache.clear()

        flt = self._filter_var.get()
        all_annots = self._annotator.all_annotations()
        items: list[tuple[str, dict]] = [
            (fn, ann) for fn, ann in all_annots.items()
            if flt == "all" or ann.get("status", STATUS_PENDING) == flt
        ]
        self._count_var.set(f"{len(items)} annotation(s) affichée(s)")

        if not items:
            cp = self._cp
            tk.Label(
                self._inner, text="Aucune annotation à afficher.",
                bg=cp.get("bg_dark", "#1e1e2e"),
                fg=cp.get("text_muted", "#6c7086"),
                font=("Segoe UI", 11),
            ).pack(pady=40)
            return

        for i, (filename, ann) in enumerate(items):
            bg = _ROW_BG_ALT if i % 2 else _ROW_BG_NORM
            self._build_row(self._inner, filename, ann, row_bg=bg)

    def _build_row(self, parent: tk.Frame, filename: str, ann: dict, row_bg: str) -> None:
        cp = self._cp
        fg = cp.get("text_primary", "#cdd6f4")
        status = ann.get("status", STATUS_PENDING)

        row = tk.Frame(parent, bg=row_bg, pady=4)
        row.pack(fill="x", padx=4, pady=2)

        # Thumbnail ────────────────────────────────────────────────
        thumb_lbl = tk.Label(row, bg=row_bg, cursor="hand2")
        thumb_lbl.pack(side="left", padx=(8, 6))
        thumb = self._load_thumb(filename)
        if thumb:
            thumb_lbl.configure(image=thumb)
            thumb_lbl.image = thumb  # type: ignore[attr-defined]
        else:
            thumb_lbl.configure(text="🖼", font=("Segoe UI", 20), fg=cp.get("text_muted", "#6c7086"))
        if self._goto_cb:
            thumb_lbl.bind("<Button-1>", lambda _e, fn=filename: self._on_goto(fn))

        # Info column ───────────────────────────────────────────────
        info = tk.Frame(row, bg=row_bg)
        info.pack(side="left", fill="both", expand=True, padx=4)

        name_lbl = tk.Label(
            info, text=filename, bg=row_bg,
            fg=cp.get("accent", "#7c6af7"),
            font=("Segoe UI", 9, "bold"), anchor="w",
            cursor="hand2" if self._goto_cb else "",
        )
        name_lbl.pack(anchor="w")
        if self._goto_cb:
            name_lbl.bind("<Button-1>", lambda _e, fn=filename: self._on_goto(fn))

        desc = ann.get("description", "") or "(aucune description)"
        tk.Label(info, text=desc[:120], bg=row_bg, fg=fg,
                 font=("Segoe UI", 9), anchor="w",
                 wraplength=380).pack(anchor="w")

        meta_parts: list[str] = []
        src = ann.get("source", "")
        if src:
            meta_parts.append(f"source: {src}")
        conf = ann.get("confidence")
        if conf is not None:
            meta_parts.append(f"conf: {conf:.2f}")
        tags = ann.get("tags", [])
        if tags:
            meta_parts.append(f"tags: {', '.join(tags[:4])}")
        if meta_parts:
            tk.Label(info, text=" | ".join(meta_parts), bg=row_bg,
                     fg=cp.get("text_muted", "#6c7086"),
                     font=("Segoe UI", 8), anchor="w").pack(anchor="w")

        # Status badge ──────────────────────────────────────────────
        status_color = {
            STATUS_PENDING:    cp.get("warning", "#f9e2af"),
            STATUS_ACCEPTED:   cp.get("success", "#a6e3a1"),
            STATUS_REJECTED:   cp.get("error", "#f38ba8"),
            STATUS_NEEDS_EDIT: cp.get("accent", "#7c6af7"),
        }.get(status, fg)
        status_label = {
            STATUS_PENDING:    "⏳ En attente",
            STATUS_ACCEPTED:   "✔ Accepté",
            STATUS_REJECTED:   "✘ Refusé",
            STATUS_NEEDS_EDIT: "✏ À corriger",
        }.get(status, status)
        tk.Label(info, text=status_label, bg=row_bg, fg=status_color,
                 font=("Segoe UI", 8, "bold"), anchor="w").pack(anchor="w")

        # Action buttons ────────────────────────────────────────────
        btns = tk.Frame(row, bg=row_bg)
        btns.pack(side="right", padx=(4, 8))

        tk.Button(
            btns, text="✔", width=3, bg=cp.get("success", "#a6e3a1"),
            fg="#1a1a2e", relief="flat", font=("Segoe UI", 11),
            command=lambda fn=filename: self._on_accept(fn),
        ).pack(side="left", padx=2)
        tk.Button(
            btns, text="✏", width=3, bg=cp.get("accent", "#7c6af7"),
            fg="#fff", relief="flat", font=("Segoe UI", 11),
            command=lambda fn=filename: self._on_edit(fn, ann),
        ).pack(side="left", padx=2)
        tk.Button(
            btns, text="✘", width=3, bg=cp.get("error", "#f38ba8"),
            fg="#fff", relief="flat", font=("Segoe UI", 11),
            command=lambda fn=filename: self._on_reject(fn),
        ).pack(side="left", padx=2)

    # ------------------------------------------------------------------
    # Thumbnail helper
    # ------------------------------------------------------------------

    def _load_thumb(self, filename: str) -> Optional[ImageTk.PhotoImage]:
        if filename in self._thumb_cache:
            return self._thumb_cache[filename]
        img = self._find_image(filename)
        if img is None:
            self._thumb_cache[filename] = None
            return None
        img.thumbnail(_THUMB_SIZE, Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        self._thumb_cache[filename] = photo
        return photo

    def _find_image(self, filename: str) -> Optional[Image.Image]:
        candidate = os.path.join(self._image_dir, filename) if self._image_dir else filename
        if os.path.isfile(candidate):
            try:
                return Image.open(candidate)
            except OSError:
                pass
        if os.path.isfile(filename):
            try:
                return Image.open(filename)
            except OSError:
                pass
        return None

    # ------------------------------------------------------------------
    # Button callbacks
    # ------------------------------------------------------------------

    def _on_accept(self, filename: str) -> None:
        self._annotator.accept_annotation(filename)
        self.refresh()

    def _on_reject(self, filename: str) -> None:
        self._annotator.reject_annotation(filename)
        self.refresh()

    def _on_edit(self, filename: str, ann: dict) -> None:
        current_desc = ann.get("description", "")
        new_desc = simpledialog.askstring(
            "Modifier la description",
            f"Description pour {filename} :",
            initialvalue=current_desc,
            parent=self,
        )
        if new_desc is not None:
            self._annotator.update_annotation_field(
                filename, description=new_desc, status=STATUS_NEEDS_EDIT
            )
            self.refresh()

    def _on_goto(self, filename: str) -> None:
        if self._goto_cb:
            self._goto_cb(filename)

    def _accept_all(self) -> None:
        flt = self._filter_var.get()
        all_annots = self._annotator.all_annotations()
        targets = [
            fn for fn, ann in all_annots.items()
            if flt == "all" or ann.get("status", STATUS_PENDING) == flt
        ]
        if not targets:
            return
        if not messagebox.askyesno(
            "Tout accepter",
            f"Accepter les {len(targets)} annotation(s) affichée(s) ?",
            parent=self,
        ):
            return
        for fn in targets:
            self._annotator.accept_annotation(fn)
        self.refresh()

    # ------------------------------------------------------------------
    # Window helpers
    # ------------------------------------------------------------------

    def _center(self, parent: tk.Misc) -> None:
        self.update_idletasks()
        try:
            px, py = parent.winfo_x(), parent.winfo_y()   # type: ignore[attr-defined]
            pw, ph = parent.winfo_width(), parent.winfo_height()  # type: ignore[attr-defined]
        except Exception:
            return
        w, h = 860, 580
        self.geometry(f"+{max(0, px + (pw - w) // 2)}+{max(0, py + (ph - h) // 2)}")
