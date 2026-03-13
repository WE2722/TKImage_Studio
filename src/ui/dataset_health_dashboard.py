"""
dataset_health_dashboard.py — Dataset health overview panel for TkImage Studio.

Displays:
  • Class distribution bar chart (matplotlib embedded in Tk)
  • Quality score distribution histogram
  • Annotation coverage stats
  • Duplicate detection summary
  • Split balance stats (if a split is loaded)
  • Action buttons: run quality analysis, run CLIP duplicates scan

Opens as a Toplevel from Tools → Santé du dataset.
"""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox
from typing import Optional

from PIL import Image

from src.core.annotation_manager import AnnotationManager
from src.core.split_manager import DatasetSplit, SplitManager
from src.utils.constants import COLOR_PALETTE

logger = logging.getLogger(__name__)

try:
    import matplotlib
    matplotlib.use("Agg")  # non-interactive backend
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    _MPL = True
except ImportError:
    _MPL = False


class DatasetHealthDashboard(tk.Toplevel):
    """Dataset health summary panel.

    Parameters
    ----------
    parent : Tk root
    annotator : AnnotationManager
    label_map : {filename: class_label}  (from SlotManager or ClassificationManager)
    quality_reports : optional dict {filename: QualityReport}
    split : optional DatasetSplit to show split balance
    color_palette : UI color palette
    """

    def __init__(
        self,
        parent: tk.Misc,
        annotator: AnnotationManager,
        label_map: Optional[dict[str, str]] = None,
        quality_reports: Optional[dict] = None,
        split: Optional[DatasetSplit] = None,
        color_palette: Optional[dict] = None,
    ) -> None:
        super().__init__(parent)
        self._annotator = annotator
        self._label_map = label_map or {}
        self._quality   = quality_reports or {}
        self._split     = split
        self._cp        = color_palette or COLOR_PALETTE
        self._charts: list = []   # keep matplotlib Figure refs alive

        self.title("Santé du dataset — TkImage Studio")
        self.geometry("920x640")
        self.configure(bg=self._cp.get("bg_dark", "#1e1e2e"))
        self.resizable(True, True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build()
        self._populate()
        self._center(parent)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        cp = self._cp
        bg = cp.get("bg_dark", "#1e1e2e")
        fg = cp.get("text_primary", "#cdd6f4")

        # Title bar
        top = tk.Frame(self, bg=bg)
        top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(top, text="🩺 Santé du dataset", bg=bg, fg=fg,
                 font=("Segoe UI", 13, "bold")).pack(side="left")
        tk.Button(top, text="🔄 Actualiser", bg=cp.get("bg_medium", "#2a2a3e"),
                  fg=fg, relief="flat", padx=8, command=self._populate).pack(side="right")

        # Main scrollable content
        wrapper = tk.Frame(self, bg=bg)
        wrapper.pack(fill="both", expand=True, padx=6, pady=4)

        canvas = tk.Canvas(wrapper, bg=bg, highlightthickness=0)
        vsb = tk.Scrollbar(wrapper, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.bind("<MouseWheel>",
                    lambda e: canvas.yview_scroll(-1 * (e.delta // 120), "units"))

        self._content = tk.Frame(canvas, bg=bg)
        inner_id = canvas.create_window((0, 0), window=self._content, anchor="nw")

        def _on_inner_cfg(_e: tk.Event) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))
        def _on_canvas_cfg(e: tk.Event) -> None:
            canvas.itemconfigure(inner_id, width=e.width)

        self._content.bind("<Configure>", _on_inner_cfg)
        canvas.bind("<Configure>", _on_canvas_cfg)

    # ------------------------------------------------------------------
    # Populate
    # ------------------------------------------------------------------

    def _populate(self) -> None:
        for child in self._content.winfo_children():
            child.destroy()
        self._charts.clear()

        cp = self._cp
        bg = cp.get("bg_dark", "#1e1e2e")
        fg = cp.get("text_primary", "#cdd6f4")
        sec_bg = cp.get("bg_panel", "#252535")

        # ── Section: Summary stats ─────────────────────────────────────
        self._section_header("📊 Résumé général")

        all_ann = self._annotator.all_annotations()
        n_annotated = sum(
            1 for v in all_ann.values()
            if v.get("description") or v.get("zone_coords") or v.get("tags")
        )
        n_images = max(len(self._label_map), len(all_ann), 1)
        pending  = self._annotator.pending_review_count()

        stats = [
            ("Images totales", str(n_images)),
            ("Annotées", f"{n_annotated} ({n_annotated*100//n_images} %)"),
            ("En attente de révision", str(pending)),
            ("Classes", str(len(set(self._label_map.values())) or "—")),
        ]
        if self._quality:
            scores = [r.composite_score for r in self._quality.values()]
            import numpy as np  # noqa: PLC0415
            stats += [
                ("Score qualité moyen", f"{np.mean(scores):.1f} / 100"),
                ("Images avec problèmes",
                 str(sum(1 for r in self._quality.values() if r.issues))),
            ]
        row_f = tk.Frame(self._content, bg=sec_bg, padx=12, pady=8)
        row_f.pack(fill="x", padx=8, pady=(0, 8))
        for i, (label, value) in enumerate(stats):
            col = i % 3
            cell = tk.Frame(row_f, bg=sec_bg)
            cell.grid(row=i // 3, column=col, padx=20, pady=4, sticky="w")
            tk.Label(cell, text=label, bg=sec_bg,
                     fg=cp.get("text_muted", "#6c7086"),
                     font=("Segoe UI", 9)).pack(anchor="w")
            tk.Label(cell, text=value, bg=sec_bg, fg=fg,
                     font=("Segoe UI", 12, "bold")).pack(anchor="w")

        # ── Section: Class distribution chart ─────────────────────────
        if self._label_map and _MPL:
            self._section_header("📈 Distribution des classes")
            self._class_distribution_chart()

        # ── Section: Quality scores histogram ─────────────────────────
        if self._quality and _MPL:
            self._section_header("🔬 Distribution des scores qualité")
            self._quality_histogram()

        # ── Section: Split balance ─────────────────────────────────────
        if self._split:
            self._section_header("✂️ Équilibre du split")
            self._split_balance_info()

        # ── Section: Annotation issues ────────────────────────────────
        if all_ann:
            self._section_header("⚠️ Annotations à problèmes")
            self._annotation_issues_list(all_ann)

        if not _MPL:
            tk.Label(self._content,
                     text="(Installez matplotlib pour voir les graphiques)",
                     bg=bg, fg=cp.get("warning", "#f9e2af"),
                     font=("Segoe UI", 9)).pack(pady=8)

    def _section_header(self, title: str) -> None:
        cp = self._cp
        bg = cp.get("bg_dark", "#1e1e2e")
        fg = cp.get("accent", "#7c6af7")
        tk.Label(self._content, text=title, bg=bg, fg=fg,
                 font=("Segoe UI", 11, "bold"),
                 anchor="w").pack(fill="x", padx=12, pady=(10, 2))
        tk.Frame(self._content, bg=cp.get("border", "#45475a"), height=1).pack(
            fill="x", padx=8, pady=(0, 4))

    def _class_distribution_chart(self) -> None:
        from collections import Counter  # noqa: PLC0415
        import numpy as np              # noqa: PLC0415
        counts = Counter(self._label_map.values())
        labels = list(counts.keys())
        values = [counts[l] for l in labels]

        cp = self._cp
        fig, ax = plt.subplots(figsize=(7, 2.8))
        fig.patch.set_facecolor(cp.get("bg_panel", "#252535"))
        ax.set_facecolor(cp.get("bg_medium", "#2a2a3e"))
        bars = ax.bar(range(len(labels)), values,
                      color=cp.get("accent", "#7c6af7"), edgecolor="none")
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=30, ha="right",
                           color=cp.get("text_secondary", "#a6adc8"), fontsize=8)
        ax.set_ylabel("Nb images", color=cp.get("text_secondary", "#a6adc8"), fontsize=9)
        ax.tick_params(colors=cp.get("text_secondary", "#a6adc8"))
        for spine in ax.spines.values():
            spine.set_edgecolor(cp.get("border", "#45475a"))
        fig.tight_layout()
        self._embed_chart(fig)

    def _quality_histogram(self) -> None:
        import numpy as np  # noqa: PLC0415
        scores = [r.composite_score for r in self._quality.values()]
        cp = self._cp
        fig, ax = plt.subplots(figsize=(7, 2.4))
        fig.patch.set_facecolor(cp.get("bg_panel", "#252535"))
        ax.set_facecolor(cp.get("bg_medium", "#2a2a3e"))
        ax.hist(scores, bins=20, color=cp.get("success", "#a6e3a1"), edgecolor="none")
        ax.set_xlabel("Score qualité (0–100)",
                      color=cp.get("text_secondary", "#a6adc8"), fontsize=9)
        ax.set_ylabel("Nb images",
                      color=cp.get("text_secondary", "#a6adc8"), fontsize=9)
        ax.tick_params(colors=cp.get("text_secondary", "#a6adc8"))
        for spine in ax.spines.values():
            spine.set_edgecolor(cp.get("border", "#45475a"))
        fig.tight_layout()
        self._embed_chart(fig)

    def _split_balance_info(self) -> None:
        assert self._split is not None
        cp = self._cp
        bg = cp.get("bg_panel", "#252535")
        fg = cp.get("text_primary", "#cdd6f4")
        f = tk.Frame(self._content, bg=bg, padx=12, pady=8)
        f.pack(fill="x", padx=8, pady=(0, 8))
        for subset, fns in [("Train", self._split.train),
                             ("Val",   self._split.val),
                             ("Test",  self._split.test)]:
            pct = len(fns) * 100 // max(self._split.total, 1)
            tk.Label(f, text=f"{subset}: {len(fns)} imgs ({pct}%)",
                     bg=bg, fg=fg, font=("Segoe UI", 10)).pack(anchor="w")

    def _annotation_issues_list(self, all_ann: dict) -> None:
        cp = self._cp
        bg = cp.get("bg_panel", "#252535")
        fg = cp.get("text_primary", "#cdd6f4")
        issues = [
            (fn, ann) for fn, ann in all_ann.items()
            if ann.get("issues") or ann.get("status") == "rejected"
        ]
        if not issues:
            tk.Label(self._content, text="✔ Aucun problème détecté.",
                     bg=cp.get("bg_dark", "#1e1e2e"),
                     fg=cp.get("success", "#a6e3a1"),
                     font=("Segoe UI", 10)).pack(padx=12, pady=4, anchor="w")
            return
        frm = tk.Frame(self._content, bg=bg, padx=8, pady=6)
        frm.pack(fill="x", padx=8, pady=(0, 8))
        for fn, ann in issues[:20]:
            ann_issues = ann.get("issues", [])
            status = ann.get("status", "")
            parts = []
            if status == "rejected":
                parts.append("refusé")
            parts.extend(ann_issues)
            tk.Label(frm, text=f"  {fn}  —  {', '.join(parts)}",
                     bg=bg, fg=cp.get("warning", "#f9e2af"),
                     font=("Courier New", 8), anchor="w").pack(anchor="w")

    def _embed_chart(self, fig: "plt.Figure") -> None:
        self._charts.append(fig)
        frame = tk.Frame(self._content, bg=self._cp.get("bg_panel", "#252535"))
        frame.pack(fill="x", padx=8, pady=(0, 8))
        canvas = FigureCanvasTkAgg(fig, master=frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="x")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _on_close(self) -> None:
        for fig in self._charts:
            try:
                plt.close(fig)
            except Exception:
                pass
        self.destroy()

    def _center(self, parent: tk.Misc) -> None:
        self.update_idletasks()
        try:
            px, py = parent.winfo_x(), parent.winfo_y()   # type: ignore[attr-defined]
            pw, ph = parent.winfo_width(), parent.winfo_height()  # type: ignore[attr-defined]
        except Exception:
            return
        w, h = 920, 640
        self.geometry(f"+{max(0, px + (pw - w)//2)}+{max(0, py + (ph - h)//2)}")
