"""
pipeline_builder.py — Visual Pipeline Builder for TkImage Studio.

PipelineBuilder is a Toplevel window that lets the user:
  • Create, rename, and delete pipelines from the library.
  • Add, remove, reorder, and configure steps.
  • Save the current pipeline to disk via PipelineLibrary.

Layout
------
┌─────────────────────────────────────────────────────────────────────┐
│  Pipeline:  [combo ▼]   [◁ Nouveau]  [✎ Renommer]  [🗑 Supprimer]  │
│  Description: ____________________________________________          │
├──────────────────────────┬──────────────────────────────────────────┤
│  Liste des étapes        │  Paramètres de l'étape sélectionnée      │
│  ┌─────────────────────┐ │  Nom : [_______________]                 │
│  │ ✓ 1. Filtre gris    │ │  Type: [combo ▼]                        │
│  │ ✓ 2. SAM Segment    │ │  Activée: [✓]                           │
│  │ ✗ 3. Export YOLO    │ │  ── Paramètres spécifiques ──            │
│  └─────────────────────┘ │  [clé]  [valeur]    [+]                 │
│  [▲] [▼]  [+ Ajouter]   │  …                                       │
│  [Dupliquer] [Supprimer] │  [Appliquer les changements]             │
├──────────────────────────┴──────────────────────────────────────────┤
│  [💾 Enregistrer]                                  [✕ Fermer]       │
└─────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from typing import Any

from src.core.pipeline_data_model import (
    Pipeline,
    PipelineStep,
    PipelineLibrary,
    STEP_TYPE_LABELS,
    VALID_STEP_TYPES,
    STEP_FILTER,
)

_STEP_TYPES = list(STEP_TYPE_LABELS.keys())
_STEP_TYPE_DISPLAY = [STEP_TYPE_LABELS[t] for t in _STEP_TYPES]


class PipelineBuilder(tk.Toplevel):
    """Full-featured pipeline editor window.

    Parameters
    ----------
    master      : parent Tk window.
    library_dir : override the default PipelineLibrary directory.
    """

    def __init__(self, master: tk.Misc, library_dir: str = "data/pipelines") -> None:
        super().__init__(master)
        self.title("Pipeline Studio — Éditeur de pipelines")
        self.geometry("820x580")
        self.minsize(700, 480)
        self.resizable(True, True)

        self._library = PipelineLibrary(library_dir)
        self._pipeline: Pipeline | None = None
        self._selected_step_id: str | None = None

        # Param rows: list of (key_var, val_var, frame)
        self._param_rows: list[tuple[tk.StringVar, tk.StringVar, tk.Frame]] = []

        self._build_ui()
        self._refresh_pipeline_list()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        # ── Top bar ──────────────────────────────────────────────────
        top = tk.Frame(self, pady=4, padx=6)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)

        tk.Label(top, text="Pipeline :").grid(row=0, column=0, sticky="w")

        self._pipeline_var = tk.StringVar()
        self._pipeline_combo = ttk.Combobox(
            top, textvariable=self._pipeline_var, state="readonly", width=30
        )
        self._pipeline_combo.grid(row=0, column=1, sticky="w", padx=4)
        self._pipeline_combo.bind("<<ComboboxSelected>>", self._on_pipeline_selected)

        tk.Button(top, text="◁ Nouveau",   command=self._on_new_pipeline).grid(row=0, column=2, padx=2)
        tk.Button(top, text="✎ Renommer",  command=self._on_rename_pipeline).grid(row=0, column=3, padx=2)
        tk.Button(top, text="🗑 Supprimer", command=self._on_delete_pipeline).grid(row=0, column=4, padx=2)

        # Description
        tk.Label(top, text="Description :").grid(row=1, column=0, sticky="w", pady=2)
        self._desc_var = tk.StringVar()
        tk.Entry(top, textvariable=self._desc_var).grid(row=1, column=1, columnspan=4, sticky="ew", padx=4)

        # ── Main pane ────────────────────────────────────────────────
        main = tk.Frame(self)
        main.grid(row=1, column=0, sticky="nsew", padx=6, pady=4)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=2)
        main.rowconfigure(0, weight=1)

        self._build_step_list_panel(main)
        self._build_step_params_panel(main)

        # ── Bottom bar ───────────────────────────────────────────────
        bot = tk.Frame(self, pady=4)
        bot.grid(row=2, column=0, sticky="ew")
        tk.Button(bot, text="💾 Enregistrer", width=16, command=self._on_save).pack(side="left", padx=10)
        tk.Button(bot, text="✕ Fermer",       width=10, command=self.destroy).pack(side="right", padx=10)

    def _build_step_list_panel(self, parent: tk.Frame) -> None:
        frame = tk.LabelFrame(parent, text="Étapes du pipeline", padx=4, pady=4)
        frame.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        # Listbox + scrollbar
        scroll = tk.Scrollbar(frame, orient="vertical")
        self._step_listbox = tk.Listbox(
            frame,
            selectmode="single",
            yscrollcommand=scroll.set,
            width=28,
            activestyle="none",
        )
        scroll.config(command=self._step_listbox.yview)
        self._step_listbox.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self._step_listbox.bind("<<ListboxSelect>>", self._on_step_selected)

        # Action buttons
        btn_frame = tk.Frame(frame)
        btn_frame.grid(row=1, column=0, columnspan=2, pady=4)

        tk.Button(btn_frame, text="▲",          width=3,  command=self._on_step_up).pack(side="left", padx=2)
        tk.Button(btn_frame, text="▼",          width=3,  command=self._on_step_down).pack(side="left", padx=2)
        tk.Button(btn_frame, text="+ Ajouter",  width=10, command=self._on_add_step).pack(side="left", padx=4)
        tk.Button(btn_frame, text="Dupliquer",  width=9,  command=self._on_duplicate_step).pack(side="left", padx=2)
        tk.Button(btn_frame, text="Supprimer",  width=9,  command=self._on_remove_step).pack(side="left", padx=2)

    def _build_step_params_panel(self, parent: tk.Frame) -> None:
        frame = tk.LabelFrame(parent, text="Paramètres de l'étape", padx=6, pady=4)
        frame.grid(row=0, column=1, sticky="nsew")
        frame.columnconfigure(1, weight=1)

        # Step name
        tk.Label(frame, text="Nom :").grid(row=0, column=0, sticky="w", pady=2)
        self._step_name_var = tk.StringVar()
        tk.Entry(frame, textvariable=self._step_name_var).grid(row=0, column=1, columnspan=2, sticky="ew")

        # Step type
        tk.Label(frame, text="Type :").grid(row=1, column=0, sticky="w", pady=2)
        self._step_type_var = tk.StringVar()
        self._step_type_combo = ttk.Combobox(
            frame, textvariable=self._step_type_var, values=_STEP_TYPE_DISPLAY, state="readonly"
        )
        self._step_type_combo.grid(row=1, column=1, columnspan=2, sticky="ew")
        self._step_type_combo.bind("<<ComboboxSelected>>", lambda e: self._on_type_changed())

        # Enabled checkbox
        self._step_enabled_var = tk.BooleanVar(value=True)
        tk.Checkbutton(frame, text="Activée", variable=self._step_enabled_var).grid(
            row=2, column=0, columnspan=3, sticky="w", pady=2
        )

        # Dynamic params
        tk.Label(frame, text="Paramètres :").grid(row=3, column=0, sticky="w", pady=(6, 0))
        tk.Button(frame, text="+ Ajouter paramètre", command=self._on_add_param).grid(
            row=3, column=1, sticky="w"
        )

        # Scrollable param area
        self._param_canvas = tk.Canvas(frame, height=200, highlightthickness=0)
        scroll = tk.Scrollbar(frame, orient="vertical", command=self._param_canvas.yview)
        self._param_canvas.configure(yscrollcommand=scroll.set)
        self._param_canvas.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=2)
        scroll.grid(row=4, column=2, sticky="ns")
        frame.rowconfigure(4, weight=1)

        self._param_inner = tk.Frame(self._param_canvas)
        self._param_canvas.create_window((0, 0), window=self._param_inner, anchor="nw")
        self._param_inner.bind(
            "<Configure>",
            lambda e: self._param_canvas.configure(scrollregion=self._param_canvas.bbox("all")),
        )

        tk.Button(frame, text="Appliquer les changements", command=self._apply_step_changes).grid(
            row=5, column=0, columnspan=3, pady=6
        )

    # ------------------------------------------------------------------
    # Pipeline-level actions
    # ------------------------------------------------------------------

    def _refresh_pipeline_list(self) -> None:
        pipelines = self._library.list_all()
        names = [p.name for p in pipelines]
        self._pipeline_combo["values"] = names
        self._all_pipelines = pipelines
        if pipelines:
            self._pipeline_combo.current(0)
            self._load_pipeline(pipelines[0])
        else:
            self._pipeline = None
            self._refresh_step_list()

    def _load_pipeline(self, pipeline: Pipeline) -> None:
        self._pipeline = pipeline
        self._desc_var.set(pipeline.description)
        self._refresh_step_list()
        self._selected_step_id = None
        self._clear_step_params()

    def _on_pipeline_selected(self, _event: Any = None) -> None:
        idx = self._pipeline_combo.current()
        if 0 <= idx < len(self._all_pipelines):
            self._load_pipeline(self._all_pipelines[idx])

    def _on_new_pipeline(self) -> None:
        name = simpledialog.askstring("Nouveau pipeline", "Nom du pipeline :", parent=self)
        if not name:
            return
        p = Pipeline(name=name.strip())
        self._library.save(p)
        self._refresh_pipeline_list()
        # Select new pipeline
        for i, pp in enumerate(self._all_pipelines):
            if pp.pipeline_id == p.pipeline_id:
                self._pipeline_combo.current(i)
                self._load_pipeline(pp)
                break

    def _on_rename_pipeline(self) -> None:
        if self._pipeline is None:
            return
        name = simpledialog.askstring(
            "Renommer", "Nouveau nom :", initialvalue=self._pipeline.name, parent=self
        )
        if not name:
            return
        self._pipeline.name = name.strip()
        self._library.save(self._pipeline)
        self._refresh_pipeline_list()

    def _on_delete_pipeline(self) -> None:
        if self._pipeline is None:
            return
        if not messagebox.askyesno(
            "Supprimer", f"Supprimer le pipeline '{self._pipeline.name}' ?", parent=self
        ):
            return
        self._library.delete(self._pipeline.pipeline_id)
        self._pipeline = None
        self._refresh_pipeline_list()

    def _on_save(self) -> None:
        if self._pipeline is None:
            messagebox.showwarning("Enregistrer", "Aucun pipeline en cours.", parent=self)
            return
        self._pipeline.description = self._desc_var.get()
        self._apply_step_changes()
        self._library.save(self._pipeline)
        messagebox.showinfo("Enregistré", f"Pipeline '{self._pipeline.name}' enregistré.", parent=self)

    # ------------------------------------------------------------------
    # Step-list actions
    # ------------------------------------------------------------------

    def _refresh_step_list(self) -> None:
        self._step_listbox.delete(0, "end")
        if self._pipeline is None:
            return
        for i, step in enumerate(self._pipeline.steps):
            mark = "✓" if step.enabled else "✗"
            self._step_listbox.insert("end", f"{mark} {i + 1}. {step.name}")

    def _selected_step_index(self) -> int | None:
        sel = self._step_listbox.curselection()
        return int(sel[0]) if sel else None

    def _on_step_selected(self, _event: Any = None) -> None:
        if self._pipeline is None:
            return
        idx = self._selected_step_index()
        if idx is None:
            return
        step = self._pipeline.steps[idx]
        self._selected_step_id = step.step_id
        self._load_step_params(step)

    def _on_step_up(self) -> None:
        if self._pipeline is None or self._selected_step_id is None:
            return
        if self._pipeline.move_step(self._selected_step_id, -1):
            self._refresh_step_list()
            # Re-select
            idx = next(
                (i for i, s in enumerate(self._pipeline.steps) if s.step_id == self._selected_step_id), None
            )
            if idx is not None:
                self._step_listbox.selection_set(idx)

    def _on_step_down(self) -> None:
        if self._pipeline is None or self._selected_step_id is None:
            return
        if self._pipeline.move_step(self._selected_step_id, +1):
            self._refresh_step_list()
            idx = next(
                (i for i, s in enumerate(self._pipeline.steps) if s.step_id == self._selected_step_id), None
            )
            if idx is not None:
                self._step_listbox.selection_set(idx)

    def _on_add_step(self) -> None:
        if self._pipeline is None:
            messagebox.showwarning("Étape", "Créez d'abord un pipeline.", parent=self)
            return
        name = simpledialog.askstring("Nouvelle étape", "Nom de l'étape :", parent=self)
        if not name:
            return
        step = PipelineStep(step_type=STEP_FILTER, name=name.strip())
        self._pipeline.add_step(step)
        self._refresh_step_list()
        # Select the new step
        new_idx = len(self._pipeline.steps) - 1
        self._step_listbox.selection_set(new_idx)
        self._selected_step_id = step.step_id
        self._load_step_params(step)

    def _on_duplicate_step(self) -> None:
        if self._pipeline is None or self._selected_step_id is None:
            return
        orig = self._pipeline.get_step(self._selected_step_id)
        if orig is None:
            return
        import copy
        dup = copy.deepcopy(orig)
        from src.core.pipeline_data_model import uuid
        dup.step_id = str(uuid.uuid4())[:8]
        dup.name    = orig.name + " (copie)"
        self._pipeline.add_step(dup)
        self._refresh_step_list()

    def _on_remove_step(self) -> None:
        if self._pipeline is None or self._selected_step_id is None:
            return
        if not messagebox.askyesno("Supprimer l'étape", "Supprimer cette étape ?", parent=self):
            return
        self._pipeline.remove_step(self._selected_step_id)
        self._selected_step_id = None
        self._refresh_step_list()
        self._clear_step_params()

    # ------------------------------------------------------------------
    # Step params panel
    # ------------------------------------------------------------------

    def _load_step_params(self, step: PipelineStep) -> None:
        self._step_name_var.set(step.name)
        # Map step_type key → display label
        display = STEP_TYPE_LABELS.get(step.step_type, step.step_type)
        if display in _STEP_TYPE_DISPLAY:
            self._step_type_combo.current(_STEP_TYPE_DISPLAY.index(display))
        self._step_enabled_var.set(step.enabled)
        self._rebuild_param_rows(step.params)

    def _clear_step_params(self) -> None:
        self._step_name_var.set("")
        self._step_type_combo.set("")
        self._step_enabled_var.set(True)
        self._rebuild_param_rows({})

    def _rebuild_param_rows(self, params: dict) -> None:
        for _, _, frm in self._param_rows:
            frm.destroy()
        self._param_rows.clear()
        for k, v in params.items():
            self._add_param_row(k, str(v))

    def _add_param_row(self, key: str = "", value: str = "") -> None:
        row_frame = tk.Frame(self._param_inner)
        row_frame.pack(fill="x", pady=1)

        k_var = tk.StringVar(value=key)
        v_var = tk.StringVar(value=value)
        tk.Entry(row_frame, textvariable=k_var, width=16).pack(side="left", padx=2)
        tk.Entry(row_frame, textvariable=v_var, width=22).pack(side="left", padx=2)

        def _remove(frm=row_frame, k=k_var, v=v_var):
            frm.destroy()
            self._param_rows = [(kk, vv, ff) for kk, vv, ff in self._param_rows if ff is not frm]

        tk.Button(row_frame, text="✕", width=2, command=_remove).pack(side="left")
        self._param_rows.append((k_var, v_var, row_frame))
        # Update scroll region
        self._param_inner.update_idletasks()
        self._param_canvas.configure(scrollregion=self._param_canvas.bbox("all"))

    def _on_add_param(self) -> None:
        self._add_param_row()

    def _on_type_changed(self) -> None:
        """Pre-fill default params when step type changes."""
        if self._pipeline is None or self._selected_step_id is None:
            return
        display = self._step_type_var.get()
        if display not in _STEP_TYPE_DISPLAY:
            return
        step_type = _STEP_TYPES[_STEP_TYPE_DISPLAY.index(display)]
        defaults = _DEFAULT_PARAMS.get(step_type, {})
        self._rebuild_param_rows(defaults)

    def _apply_step_changes(self) -> None:
        if self._pipeline is None or self._selected_step_id is None:
            return
        step = self._pipeline.get_step(self._selected_step_id)
        if step is None:
            return
        step.name    = self._step_name_var.get().strip() or step.name
        step.enabled = self._step_enabled_var.get()

        display = self._step_type_var.get()
        if display in _STEP_TYPE_DISPLAY:
            step.step_type = _STEP_TYPES[_STEP_TYPE_DISPLAY.index(display)]

        # Collect params (skip rows with empty keys)
        step.params = {}
        for k_var, v_var, _ in self._param_rows:
            k = k_var.get().strip()
            v = v_var.get().strip()
            if k:
                step.params[k] = v

        self._refresh_step_list()


# ---------------------------------------------------------------------------
# Default parameters per step type
# ---------------------------------------------------------------------------

_DEFAULT_PARAMS: dict[str, dict] = {
    STEP_FILTER: {
        "filter_name": "apply_grayscale",
    },
    "sam_segment": {
        "model_path": "",
        "source_tag": "sam_pipeline",
        "confidence": "0.9",
    },
    "gdino_detect": {
        "prompt": "object",
        "box_threshold":  "0.3",
        "text_threshold": "0.25",
    },
    "optical_flow": {
        "key_indices": "0,-1",
    },
    "quality_check": {
        "min_score":   "40",
        "flag_on_fail": "true",
    },
    "export": {
        "format":     "yolo",
        "output_dir": "data/exports/pipeline_run",
    },
    "custom": {
        "callable": "",
    },
}
