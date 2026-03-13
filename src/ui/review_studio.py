"""
review_studio.py — Combined Review Studio for TkImage Studio.

ReviewStudio is a Toplevel window that merges three complementary
views into a single interface:

  Left panel   — Annotation review queue (list of images with status badges)
  Centre panel — Side-by-side image comparison + quality details
  Right panel  — Quality scores and actions (accept / reject / flag)

Layout
------
┌──────────────────────────────────────────────────────────────────────┐
│  [Filtre: Tous ▼]   [✔ Tout accepter]   [↻ Rafraîchir]              │
├──────────────────┬──────────────────────────┬────────────────────────┤
│  FILE DE REVUE   │  IMAGE (original+overlay) │  QUALITE & ACTIONS     │
│  ┌────────────┐  │  ┌────────────────────┐  │  Score : 87/100        │
│  │ ✓ cat.jpg  │  │  │                    │  │  Netteté  : ██████ OK  │
│  │ ? dog.jpg  │  │  │   image affichée   │  │  Luminosité: ████── OK │
│  │ ✗ noise.jpg│  │  │                    │  │  Problèmes :           │
│  └────────────┘  │  └────────────────────┘  │   • low_sharpness      │
│                  │  Description :            │                        │
│                  │  [_________________]      │  Source: sam_pipeline  │
│                  │  Tags : tag1, tag2        │  Confiance: 0.92       │
│                  │  Annotations: bbox        │                        │
│                  │                           │  [✔ Accepter]          │
│                  │                           │  [✏ Éditer]            │
│                  │                           │  [✗ Rejeter]           │
└──────────────────┴──────────────────────────┴────────────────────────┘
"""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Any

from src.core.annotation_manager import (
    AnnotationManager,
    STATUS_PENDING,
    STATUS_ACCEPTED,
    STATUS_REJECTED,
    STATUS_NEEDS_EDIT,
    VALID_STATUSES,
)

try:
    from PIL import ImageTk, Image as PILImage
    _PIL_OK = True
except ImportError:
    _PIL_OK = False

_STATUS_COLOR = {
    STATUS_PENDING:    "#f0ad4e",  # orange
    STATUS_ACCEPTED:   "#5cb85c",  # green
    STATUS_REJECTED:   "#d9534f",  # red
    STATUS_NEEDS_EDIT: "#5bc0de",  # blue
}
_STATUS_LABEL = {
    STATUS_PENDING:    "En attente",
    STATUS_ACCEPTED:   "Acceptée",
    STATUS_REJECTED:   "Rejetée",
    STATUS_NEEDS_EDIT: "À modifier",
}

_THUMB_SIZE = (80, 80)
_PREVIEW_MAX = 380


class ReviewStudio(tk.Toplevel):
    """Three-panel review studio combining queue, image preview, and quality info.

    Parameters
    ----------
    master    : parent Tk window.
    annotator : AnnotationManager holding current annotations.
    slots     : list of ImageSlot objects from the current session.
    """

    def __init__(
        self,
        master:    tk.Misc,
        annotator: AnnotationManager,
        slots:     list,
    ) -> None:
        super().__init__(master)
        self.title("Review Studio")
        self.geometry("1100x640")
        self.minsize(800, 480)
        self.resizable(True, True)

        self._annotator  = annotator
        self._slots      = slots
        self._filter_status = tk.StringVar(value="Tous")

        # Current selection
        self._current_fname: str | None = None
        self._thumbs: dict[str, Any] = {}   # fname → ImageTk.PhotoImage

        self._build_ui()
        self._refresh_queue()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        # ── Toolbar ──────────────────────────────────────────────────
        toolbar = tk.Frame(self, pady=4, padx=6, relief="ridge", bd=1)
        toolbar.grid(row=0, column=0, sticky="ew")

        tk.Label(toolbar, text="Filtre :").pack(side="left")
        filter_opts = ["Tous"] + list(VALID_STATUSES)
        ttk.Combobox(
            toolbar,
            textvariable=self._filter_status,
            values=filter_opts,
            state="readonly",
            width=14,
        ).pack(side="left", padx=4)
        self._filter_status.trace_add("write", lambda *_: self._refresh_queue())

        tk.Button(toolbar, text="✔ Tout accepter", command=self._accept_all).pack(side="left", padx=8)
        tk.Button(toolbar, text="↻ Rafraîchir",    command=self._refresh_queue).pack(side="left")
        tk.Button(toolbar, text="✕ Fermer",         command=self.destroy).pack(side="right", padx=8)

        # ── Three-panel layout ───────────────────────────────────────
        paned = tk.PanedWindow(self, orient="horizontal", sashwidth=5, sashrelief="raised")
        paned.grid(row=1, column=0, sticky="nsew")
        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)

        self._left_panel  = self._build_left_panel(paned)
        self._centre_panel = self._build_centre_panel(paned)
        self._right_panel = self._build_right_panel(paned)

        paned.add(self._left_panel,   minsize=180)
        paned.add(self._centre_panel, minsize=350)
        paned.add(self._right_panel,  minsize=200)

    # ── Left: review queue ──────────────────────────────────────────

    def _build_left_panel(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        scroll = tk.Scrollbar(frame, orient="vertical")
        self._queue_listbox = tk.Listbox(
            frame,
            selectmode="single",
            yscrollcommand=scroll.set,
            activestyle="none",
            width=22,
        )
        scroll.config(command=self._queue_listbox.yview)
        self._queue_listbox.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        # Pending count label
        self._count_var = tk.StringVar()
        tk.Label(frame, textvariable=self._count_var, anchor="w", fg="gray").grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=4
        )

        self._queue_listbox.bind("<<ListboxSelect>>", self._on_queue_select)
        return frame

    # ── Centre: image preview ────────────────────────────────────────

    def _build_centre_panel(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        # Image canvas
        self._preview_canvas = tk.Canvas(frame, bg="#1e1e1e", cursor="crosshair")
        self._preview_canvas.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)

        # Meta info below image
        info_frame = tk.Frame(frame, padx=6)
        info_frame.grid(row=1, column=0, sticky="ew")
        info_frame.columnconfigure(1, weight=1)

        tk.Label(info_frame, text="Description :").grid(row=0, column=0, sticky="w")
        self._desc_var = tk.StringVar()
        tk.Entry(info_frame, textvariable=self._desc_var).grid(row=0, column=1, sticky="ew", padx=4)
        tk.Button(info_frame, text="✎", width=3, command=self._save_description).grid(row=0, column=2)

        tk.Label(info_frame, text="Tags :").grid(row=1, column=0, sticky="w")
        self._tags_var = tk.StringVar()
        tk.Label(info_frame, textvariable=self._tags_var, fg="#555", anchor="w").grid(
            row=1, column=1, columnspan=2, sticky="ew"
        )

        tk.Label(info_frame, text="Annotations :").grid(row=2, column=0, sticky="w")
        self._ann_summary_var = tk.StringVar()
        tk.Label(info_frame, textvariable=self._ann_summary_var, fg="#555", anchor="w").grid(
            row=2, column=1, columnspan=2, sticky="ew"
        )

        return frame

    # ── Right: quality + actions ─────────────────────────────────────

    def _build_right_panel(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, padx=8, pady=6)
        frame.columnconfigure(0, weight=1)

        # Quality score
        tk.Label(frame, text="Qualité", font=("", 11, "bold")).grid(row=0, column=0, sticky="w")
        self._score_var = tk.StringVar(value="—")
        tk.Label(frame, textvariable=self._score_var, font=("", 14, "bold"), fg="#337ab7").grid(
            row=1, column=0, sticky="w"
        )

        # Quality bars
        self._quality_frame = tk.Frame(frame)
        self._quality_frame.grid(row=2, column=0, sticky="ew", pady=4)

        # Issues
        tk.Label(frame, text="Problèmes :", font=("", 9, "bold")).grid(row=3, column=0, sticky="w", pady=(6, 0))
        self._issues_var = tk.StringVar(value="(aucun)")
        tk.Label(frame, textvariable=self._issues_var, fg="#c0392b", justify="left", wraplength=180).grid(
            row=4, column=0, sticky="w"
        )

        ttk.Separator(frame, orient="horizontal").grid(row=5, column=0, sticky="ew", pady=8)

        # Annotation metadata
        tk.Label(frame, text="Source :").grid(row=6, column=0, sticky="w")
        self._source_var = tk.StringVar(value="—")
        tk.Label(frame, textvariable=self._source_var, fg="#555").grid(row=7, column=0, sticky="w")

        tk.Label(frame, text="Confiance :").grid(row=8, column=0, sticky="w", pady=(4, 0))
        self._conf_var = tk.StringVar(value="—")
        tk.Label(frame, textvariable=self._conf_var, fg="#555").grid(row=9, column=0, sticky="w")

        tk.Label(frame, text="Statut :").grid(row=10, column=0, sticky="w", pady=(4, 0))
        self._status_label_var = tk.StringVar(value="—")
        self._status_badge = tk.Label(frame, textvariable=self._status_label_var,
                                       font=("", 9, "bold"), width=14, relief="groove")
        self._status_badge.grid(row=11, column=0, sticky="w")

        ttk.Separator(frame, orient="horizontal").grid(row=12, column=0, sticky="ew", pady=8)

        # Action buttons
        tk.Label(frame, text="Actions :", font=("", 9, "bold")).grid(row=13, column=0, sticky="w")

        btn_cfg = {"width": 14, "pady": 2}
        tk.Button(frame, text="✔ Accepter",    bg="#5cb85c", fg="white",
                  command=self._on_accept, **btn_cfg).grid(row=14, column=0, pady=2)
        tk.Button(frame, text="✏ À modifier",  bg="#5bc0de", fg="white",
                  command=self._on_flag_edit, **btn_cfg).grid(row=15, column=0, pady=2)
        tk.Button(frame, text="✗ Rejeter",     bg="#d9534f", fg="white",
                  command=self._on_reject, **btn_cfg).grid(row=16, column=0, pady=2)

        return frame

    # ------------------------------------------------------------------
    # Queue management
    # ------------------------------------------------------------------

    def _refresh_queue(self) -> None:
        self._queue_listbox.delete(0, "end")
        self._fnames: list[str] = []

        status_filter = self._filter_status.get()

        # Build the visible set from slots
        for slot in self._slots:
            if slot.image is None:
                continue
            fname = os.path.basename(slot.path) if slot.path else f"slot_{slot.slot_id}.jpg"
            ann = self._annotator.get_annotation(fname) or {}
            status = ann.get("status", STATUS_PENDING)
            if status_filter != "Tous" and status != status_filter:
                continue
            self._fnames.append(fname)

        for fname in self._fnames:
            ann = self._annotator.get_annotation(fname) or {}
            status = ann.get("status", STATUS_PENDING)
            badge = _STATUS_LABEL.get(status, status)
            self._queue_listbox.insert("end", f"[{badge[:3]}] {fname[:20]}")

        pending = self._annotator.pending_review_count()
        self._count_var.set(f"{pending} en attente  |  {len(self._fnames)} affichées")

        # Re-select current if still visible
        if self._current_fname and self._current_fname in self._fnames:
            idx = self._fnames.index(self._current_fname)
            self._queue_listbox.selection_set(idx)
            self._queue_listbox.see(idx)

    def _on_queue_select(self, _event: Any = None) -> None:
        sel = self._queue_listbox.curselection()
        if not sel:
            return
        fname = self._fnames[int(sel[0])]
        self._current_fname = fname
        self._load_image_preview(fname)
        self._load_annotation_info(fname)
        self._load_quality_info(fname)

    # ------------------------------------------------------------------
    # Image preview
    # ------------------------------------------------------------------

    def _load_image_preview(self, fname: str) -> None:
        if not _PIL_OK:
            self._preview_canvas.delete("all")
            self._preview_canvas.create_text(
                100, 100, text="PIL non disponible", fill="white"
            )
            return

        # Find the PIL image in slots
        pil_img = None
        for slot in self._slots:
            sname = os.path.basename(slot.path) if slot.path else f"slot_{slot.slot_id}.jpg"
            if sname == fname and slot.image is not None:
                pil_img = slot.image
                break

        self._preview_canvas.delete("all")
        if pil_img is None:
            self._preview_canvas.create_text(100, 100, text="(image non disponible)", fill="white")
            return

        # Fit to canvas
        cw = self._preview_canvas.winfo_width() or _PREVIEW_MAX
        ch = self._preview_canvas.winfo_height() or _PREVIEW_MAX
        img = pil_img.copy()
        img.thumbnail((max(cw, 200), max(ch, 200)))
        photo = ImageTk.PhotoImage(img)
        self._thumbs["__preview__"] = photo  # keep reference
        x, y = cw // 2, ch // 2
        self._preview_canvas.create_image(x, y, image=photo, anchor="center")

        # Draw annotation overlay if present
        ann = self._annotator.get_annotation(fname) or {}
        coords = ann.get("zone_coords")
        if coords and len(coords) == 4:
            # Scale bbox to canvas
            orig_w, orig_h = pil_img.size
            disp_w, disp_h = img.size
            sx = disp_w / orig_w
            sy = disp_h / orig_h
            ox = x - disp_w // 2
            oy = y - disp_h // 2
            x1 = ox + coords[0] * sx
            y1 = oy + coords[1] * sy
            x2 = ox + coords[2] * sx
            y2 = oy + coords[3] * sy
            self._preview_canvas.create_rectangle(x1, y1, x2, y2, outline="#00ff00", width=2)

    # ------------------------------------------------------------------
    # Annotation info
    # ------------------------------------------------------------------

    def _load_annotation_info(self, fname: str) -> None:
        ann = self._annotator.get_annotation(fname) or {}
        self._desc_var.set(ann.get("description", ""))
        tags = ann.get("tags") or []
        self._tags_var.set(", ".join(tags) if tags else "(aucun)")
        coords = ann.get("zone_coords")
        if coords:
            kind = "bbox" if len(coords) == 4 else f"polygon ({len(coords)//2} pts)"
        else:
            kind = "(aucune)"
        self._ann_summary_var.set(kind)

        status = ann.get("status", STATUS_PENDING)
        self._status_label_var.set(_STATUS_LABEL.get(status, status))
        color = _STATUS_COLOR.get(status, "#888")
        self._status_badge.config(bg=color, fg="white")

        self._source_var.set(ann.get("source", "—") or "—")
        conf = ann.get("confidence")
        self._conf_var.set(f"{conf:.2f}" if conf is not None else "—")

    # ------------------------------------------------------------------
    # Quality info
    # ------------------------------------------------------------------

    def _load_quality_info(self, fname: str) -> None:
        # Clear previous bars
        for w in self._quality_frame.winfo_children():
            w.destroy()

        try:
            from src.core.quality_analyzer import QualityAnalyzer
            pil_img = None
            for slot in self._slots:
                sname = os.path.basename(slot.path) if slot.path else f"slot_{slot.slot_id}.jpg"
                if sname == fname and slot.image is not None:
                    pil_img = slot.image
                    break
            if pil_img is None:
                raise ValueError("image manquante")

            report = QualityAnalyzer.analyze(pil_img)

            self._score_var.set(f"{report.composite_score:.0f}/100")
            self._issues_var.set("\n".join(f"• {i}" for i in report.issues) or "(aucun)")

            # Quality bars
            metrics = [
                ("Netteté",     min(report.sharpness / 1000, 1.0)),
                ("Luminosité",  1.0 - abs(report.brightness - 128) / 128),
                ("Contraste",   min(report.contrast / 80, 1.0)),
            ]
            for row_idx, (label, fraction) in enumerate(metrics):
                tk.Label(self._quality_frame, text=label, width=10, anchor="w").grid(
                    row=row_idx, column=0, sticky="w"
                )
                bar_bg = tk.Frame(self._quality_frame, bg="#ddd", width=100, height=12)
                bar_bg.grid(row=row_idx, column=1, sticky="w", padx=4, pady=1)
                bar_bg.grid_propagate(False)
                fill_w = max(2, int(fraction * 100))
                color  = "#5cb85c" if fraction >= 0.5 else "#d9534f"
                tk.Frame(bar_bg, bg=color, width=fill_w, height=12).place(x=0, y=0)

        except Exception:  # noqa: BLE001
            self._score_var.set("—")
            self._issues_var.set("(analyse non disponible)")

    # ------------------------------------------------------------------
    # Description save
    # ------------------------------------------------------------------

    def _save_description(self) -> None:
        if self._current_fname is None:
            return
        new_desc = self._desc_var.get()
        ann = self._annotator.get_annotation(self._current_fname) or {}
        self._annotator.set_annotation(
            self._current_fname,
            description = new_desc,
            zone_coords = ann.get("zone_coords"),
            tags        = ann.get("tags"),
            status      = ann.get("status", STATUS_PENDING),
        )

    # ------------------------------------------------------------------
    # Action buttons
    # ------------------------------------------------------------------

    def _on_accept(self) -> None:
        if self._current_fname is None:
            return
        self._annotator.accept_annotation(self._current_fname)
        self._refresh_queue()
        self._load_annotation_info(self._current_fname)

    def _on_flag_edit(self) -> None:
        if self._current_fname is None:
            return
        self._annotator.flag_for_edit(self._current_fname)
        self._refresh_queue()
        self._load_annotation_info(self._current_fname)

    def _on_reject(self) -> None:
        if self._current_fname is None:
            return
        if messagebox.askyesno("Rejeter", f"Rejeter l'annotation de '{self._current_fname}' ?", parent=self):
            self._annotator.reject_annotation(self._current_fname)
            self._refresh_queue()
            self._load_annotation_info(self._current_fname)

    def _accept_all(self) -> None:
        if not messagebox.askyesno(
            "Tout accepter", "Accepter toutes les annotations visibles ?", parent=self
        ):
            return
        for fname in list(self._fnames):
            self._annotator.accept_annotation(fname)
        self._refresh_queue()
