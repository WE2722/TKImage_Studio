"""
pipeline_run_dialog.py — Pipeline Run Dialog for TkImage Studio.

PipelineRunDialog lets the user:
  • Select a saved pipeline from the library.
  • Confirm the input images (loaded from the current session).
  • Start execution and monitor step-by-step progress in real time.
  • View the execution log on completion.

The pipeline runs via PipelineExecutor on a TaskQueue background thread.
All GUI updates are delivered via root.after(0, callback).
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Any

from src.core.pipeline_data_model import PipelineLibrary, Pipeline
from src.core.pipeline_executor import PipelineExecutor
from src.core.annotation_manager import AnnotationManager


class PipelineRunDialog(tk.Toplevel):
    """Modal-style dialog to select and run a pipeline.

    Parameters
    ----------
    master      : parent window.
    annotator   : AnnotationManager holding current session annotations.
    slots       : list of ImageSlot objects from the active session.
    library_dir : override default pipeline library directory.
    """

    def __init__(
        self,
        master:      tk.Misc,
        annotator:   AnnotationManager,
        slots:       list,
        library_dir: str = "data/pipelines",
    ) -> None:
        super().__init__(master)
        self.title("Exécuter un pipeline")
        self.geometry("560x480")
        self.resizable(True, True)
        self.grab_set()  # modal

        self._annotator  = annotator
        self._slots      = slots
        self._library    = PipelineLibrary(library_dir)
        self._pipeline: Pipeline | None = None
        self._running    = False

        self._build_ui()
        self._refresh_pipeline_list()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        # ── Pipeline selection ───────────────────────────────────────
        sel_frame = tk.LabelFrame(self, text="Pipeline à exécuter", padx=6, pady=4)
        sel_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        sel_frame.columnconfigure(1, weight=1)

        tk.Label(sel_frame, text="Pipeline :").grid(row=0, column=0, sticky="w")
        self._pipeline_var = tk.StringVar()
        self._pipeline_combo = ttk.Combobox(
            sel_frame, textvariable=self._pipeline_var, state="readonly"
        )
        self._pipeline_combo.grid(row=0, column=1, sticky="ew", padx=4)
        self._pipeline_combo.bind("<<ComboboxSelected>>", self._on_pipeline_selected)

        # Pipeline info
        self._info_var = tk.StringVar(value="—")
        tk.Label(sel_frame, textvariable=self._info_var, fg="gray", justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=2
        )

        # ── Images summary ───────────────────────────────────────────
        img_frame = tk.LabelFrame(self, text="Images d'entrée (session courante)", padx=6, pady=4)
        img_frame.grid(row=1, column=0, sticky="ew", padx=10, pady=4)

        n_images = sum(1 for s in self._slots if s.image is not None)
        tk.Label(
            img_frame,
            text=f"{n_images} image(s) chargée(s) dans la session.",
        ).pack(anchor="w")

        # ── Progress + Log area ──────────────────────────────────────
        prog_frame = tk.LabelFrame(self, text="Progression", padx=6, pady=4)
        prog_frame.grid(row=2, column=0, sticky="nsew", padx=10, pady=4)
        prog_frame.columnconfigure(0, weight=1)
        prog_frame.rowconfigure(1, weight=1)

        self._progress_var = tk.DoubleVar(value=0.0)
        self._progress_label_var = tk.StringVar(value="En attente…")
        tk.Label(prog_frame, textvariable=self._progress_label_var, anchor="w").grid(
            row=0, column=0, sticky="ew"
        )
        self._progressbar = ttk.Progressbar(
            prog_frame, variable=self._progress_var, maximum=100, mode="determinate"
        )
        self._progressbar.grid(row=1, column=0, sticky="ew", pady=2)

        # Log text
        log_scroll = tk.Scrollbar(prog_frame, orient="vertical")
        self._log_text = tk.Text(
            prog_frame,
            height=10,
            state="disabled",
            wrap="word",
            yscrollcommand=log_scroll.set,
        )
        log_scroll.config(command=self._log_text.yview)
        self._log_text.grid(row=2, column=0, sticky="nsew", pady=2)
        log_scroll.grid(row=2, column=1, sticky="ns")
        prog_frame.rowconfigure(2, weight=1)

        # ── Buttons ──────────────────────────────────────────────────
        btn_frame = tk.Frame(self, pady=6)
        btn_frame.grid(row=3, column=0)
        self._run_btn   = tk.Button(btn_frame, text="▶ Exécuter", width=14, command=self._on_run)
        self._close_btn = tk.Button(btn_frame, text="✕ Fermer",   width=10, command=self._on_close)
        self._run_btn.pack(side="left", padx=10)
        self._close_btn.pack(side="left", padx=10)

    # ------------------------------------------------------------------
    # Pipeline list
    # ------------------------------------------------------------------

    def _refresh_pipeline_list(self) -> None:
        pipelines = self._library.list_all()
        self._all_pipelines = pipelines
        self._pipeline_combo["values"] = [p.name for p in pipelines]
        if pipelines:
            self._pipeline_combo.current(0)
            self._select_pipeline(pipelines[0])
        else:
            self._info_var.set("Aucun pipeline enregistré. Utilisez Pipeline Studio pour en créer un.")

    def _on_pipeline_selected(self, _event: Any = None) -> None:
        idx = self._pipeline_combo.current()
        if 0 <= idx < len(self._all_pipelines):
            self._select_pipeline(self._all_pipelines[idx])

    def _select_pipeline(self, pipeline: Pipeline) -> None:
        self._pipeline = pipeline
        n_steps = len(pipeline.enabled_steps())
        tags = ", ".join(pipeline.tags) if pipeline.tags else "—"
        self._info_var.set(
            f"{n_steps} étape(s) activée(s)  |  Tags: {tags}\n{pipeline.description or '(pas de description)'}"
        )

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def _on_run(self) -> None:
        if self._running:
            return
        if self._pipeline is None:
            messagebox.showwarning("Aucun pipeline", "Sélectionnez un pipeline.", parent=self)
            return

        images: dict = {}
        import os
        for slot in self._slots:
            if slot.image is not None:
                fname = os.path.basename(slot.path) if slot.path else f"slot_{slot.slot_id}.jpg"
                images[fname] = slot.image

        if not images:
            messagebox.showwarning("Aucune image", "Aucune image chargée dans la session.", parent=self)
            return

        self._running = True
        self._run_btn.config(state="disabled")
        self._clear_log()
        self._progress_var.set(0)
        self._progress_label_var.set("Démarrage…")

        executor = PipelineExecutor(
            pipeline    = self._pipeline,
            images      = images,
            annotator   = self._annotator,
            on_progress = self._on_progress,
            on_complete = self._on_complete,
            on_error    = self._on_step_error,
        )

        thread = threading.Thread(target=executor.run, daemon=True)
        thread.start()

    def _on_progress(self, step_idx: int, total: int, message: str) -> None:
        pct = (step_idx / total * 100) if total > 0 else 0
        self.after(0, lambda: self._update_progress(pct, message))

    def _update_progress(self, pct: float, message: str) -> None:
        self._progress_var.set(pct)
        self._progress_label_var.set(message)
        self._append_log(message)

    def _on_complete(self, context: dict) -> None:
        log_lines = context.get("log", [])
        self.after(0, lambda: self._finish(log_lines))

    def _finish(self, log_lines: list[str]) -> None:
        self._progress_var.set(100)
        self._progress_label_var.set("✔ Pipeline terminé.")
        for line in log_lines:
            self._append_log(line)
        self._running = False
        self._run_btn.config(state="normal")
        messagebox.showinfo("Pipeline terminé", "Exécution du pipeline réussie.", parent=self)

    def _on_step_error(self, step: Any, exc: Exception) -> None:
        msg = f"[ERREUR] {step.name if step else '?'}: {exc}"
        self.after(0, lambda: self._append_log(msg))

    # ------------------------------------------------------------------
    # Log helpers
    # ------------------------------------------------------------------

    def _append_log(self, line: str) -> None:
        self._log_text.config(state="normal")
        self._log_text.insert("end", line + "\n")
        self._log_text.see("end")
        self._log_text.config(state="disabled")

    def _clear_log(self) -> None:
        self._log_text.config(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.config(state="disabled")

    # ------------------------------------------------------------------
    # Close
    # ------------------------------------------------------------------

    def _on_close(self) -> None:
        if self._running:
            if not messagebox.askyesno(
                "Fermer", "Un pipeline est en cours d'exécution. Fermer quand même ?", parent=self
            ):
                return
        self.grab_release()
        self.destroy()
