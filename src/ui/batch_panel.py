"""
batch_panel.py — Batch operations panel for TkImage Studio v2.0.

A collapsible drawer at the bottom of the main window. Shows a list of
open slots (with checkboxes), a dropdown to pick the operation, a settings
section for parameters, a progress bar, and a per-slot result log.

Batch operations run in a background thread and report progress back to
the UI via root.after().
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

from src.utils.constants import COLOR_PALETTE, FONT_SMALL, FONT_BOLD, FONT_UI
import src.core.image_processor as ip


class BatchPanel(tk.Frame):
    """Collapsible batch-operations drawer.

    Parameters
    ----------
    master : tk.Widget
        Parent widget (typically MainWindow root).
    slot_manager : SlotManager
        Access to all open slots.
    callbacks : dict[str, Callable]
        Must include: 'refresh_slot_after_batch' called with slot_id after
        each batch step so the main window can update its viewer.
    color_palette : dict | None
        Override for theme switching.
    """

    _OPERATIONS = [
        ("— Sélectionner une opération —", None),
        ("Convertir en niveaux de gris",   "grayscale"),
        ("Flou gaussien",                   "blur"),
        ("Améliorer netteté",               "sharpen"),
        ("Contraste auto",                  "autocontrast"),
        ("Égaliser histogramme",            "equalize"),
        ("Débruitage (denoise)",            "denoise"),
        ("Détecter les contours",           "edge_detect"),
        ("Embossage",                       "emboss"),
        ("Postérisation",                   "posterize"),
        ("Solarisation",                    "solarize"),
        ("Rotation 90°",                    "rotate90"),
        ("Redimensionner…",                 "resize"),
        ("Exporter JPEG…",                  "export_jpeg"),
        ("Exporter PNG…",                   "export_png"),
        ("Assigner étiquette…",             "assign_label"),
        ("Copier annotation depuis S1",     "copy_annotation"),
        ("Enregistrer tout",               "save_all"),
    ]

    def __init__(
        self,
        master: tk.Widget,
        slot_manager,
        callbacks: dict[str, Callable],
        color_palette: Optional[dict] = None,
    ) -> None:
        self._cp = color_palette or COLOR_PALETTE
        super().__init__(
            master,
            bg=self._cp["bg_panel"],
            relief="flat",
        )
        self._sm       = slot_manager
        self._cb       = callbacks
        self._running  = False
        self._check_vars: dict[int, tk.BooleanVar] = {}
        self._build()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        """Build the full panel layout."""
        self.columnconfigure(0, weight=1, minsize=180)
        self.columnconfigure(1, weight=2, minsize=220)
        self.columnconfigure(2, weight=2, minsize=220)

        # ── Title row ─────────────────────────────────────────────────
        title_row = tk.Frame(self, bg=self._cp["bg_light"])
        title_row.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 2))
        tk.Label(
            title_row,
            text="  Opérations par lot",
            bg=self._cp["bg_light"],
            fg=self._cp["text_primary"],
            font=FONT_BOLD,
        ).pack(side="left", padx=4, pady=3)

        # ── Column 0 : slot list ───────────────────────────────────────
        col0 = tk.Frame(self, bg=self._cp["bg_panel"])
        col0.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)

        tk.Label(
            col0,
            text="Slots à traiter",
            bg=self._cp["bg_panel"],
            fg=self._cp["text_secondary"],
            font=FONT_SMALL,
        ).pack(anchor="w")

        self._slot_list_frame = tk.Frame(col0, bg=self._cp["bg_dark"])
        self._slot_list_frame.pack(fill="both", expand=True)

        # Select-all checkbox
        self._select_all_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            col0,
            text="Tout sélectionner",
            variable=self._select_all_var,
            command=self._on_select_all,
            bg=self._cp["bg_panel"],
            fg=self._cp["text_primary"],
            selectcolor=self._cp["bg_dark"],
            font=FONT_SMALL,
        ).pack(anchor="w", pady=(4, 0))

        # ── Column 1 : operation + params ─────────────────────────────
        col1 = tk.Frame(self, bg=self._cp["bg_panel"])
        col1.grid(row=1, column=1, sticky="nsew", padx=4, pady=4)

        tk.Label(
            col1,
            text="Opération",
            bg=self._cp["bg_panel"],
            fg=self._cp["text_secondary"],
            font=FONT_SMALL,
        ).grid(row=0, column=0, sticky="w")

        self._op_var = tk.StringVar(value=self._OPERATIONS[0][0])
        op_labels = [label for label, _ in self._OPERATIONS]
        self._op_combo = ttk.Combobox(
            col1,
            textvariable=self._op_var,
            values=op_labels,
            state="readonly",
            width=30,
        )
        self._op_combo.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        self._op_combo.bind("<<ComboboxSelected>>", self._on_op_change)

        # Parameter frame (shown when op needs a param)
        self._param_frame = tk.Frame(col1, bg=self._cp["bg_panel"])
        self._param_frame.grid(row=2, column=0, columnspan=2, sticky="ew")

        # ── Column 2 : progress + log ─────────────────────────────────
        col2 = tk.Frame(self, bg=self._cp["bg_panel"])
        col2.grid(row=1, column=2, sticky="nsew", padx=4, pady=4)

        tk.Label(
            col2,
            text="Progression / Résultat",
            bg=self._cp["bg_panel"],
            fg=self._cp["text_secondary"],
            font=FONT_SMALL,
        ).pack(anchor="w")

        self._progress = ttk.Progressbar(col2, mode="determinate", length=200)
        self._progress.pack(fill="x", pady=(0, 4))

        log_scroll = tk.Scrollbar(col2, orient="vertical")
        self._log_text = tk.Text(
            col2,
            height=4,
            bg=self._cp["bg_dark"],
            fg=self._cp["text_secondary"],
            font=FONT_SMALL,
            relief="flat",
            state="disabled",
            wrap="word",
            yscrollcommand=log_scroll.set,
        )
        log_scroll.config(command=self._log_text.yview)
        self._log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        # ── Action buttons ─────────────────────────────────────────────
        btn_row = tk.Frame(self, bg=self._cp["bg_panel"])
        btn_row.grid(row=2, column=0, columnspan=3, sticky="e", padx=8, pady=4)

        self._btn_run = tk.Button(
            btn_row,
            text="▶  Exécuter",
            bg=self._cp["accent"],
            fg="#ffffff",
            activebackground=self._cp["accent_hover"],
            activeforeground="#ffffff",
            relief="flat",
            font=FONT_BOLD,
            cursor="hand2",
            command=self._run_batch,
            padx=10, pady=4,
        )
        self._btn_run.pack(side="left", padx=4)

        tk.Button(
            btn_row,
            text="Effacer log",
            bg=self._cp["bg_medium"],
            fg=self._cp["text_secondary"],
            relief="flat",
            font=FONT_SMALL,
            command=self._clear_log,
            cursor="hand2",
        ).pack(side="left", padx=4)

    # ------------------------------------------------------------------
    # Slot list refresh
    # ------------------------------------------------------------------

    def refresh(
        self,
        slots: list,                    # list[ImageSlot]
        color_palette: Optional[dict] = None,
    ) -> None:
        """Rebuild the slot checkbox list."""
        if color_palette:
            self._cp = color_palette
        for child in self._slot_list_frame.winfo_children():
            child.destroy()
        self._check_vars.clear()

        for slot in slots:
            var = tk.BooleanVar(value=False)
            self._check_vars[slot.slot_id] = var
            row = tk.Frame(self._slot_list_frame, bg=self._cp["bg_dark"])
            row.pack(fill="x", pady=1)
            tk.Checkbutton(
                row,
                variable=var,
                bg=self._cp["bg_dark"],
                fg=self._cp["text_primary"],
                selectcolor=self._cp["bg_medium"],
                activebackground=self._cp["bg_dark"],
            ).pack(side="left")
            fname = slot.path.split("/")[-1].split("\\")[-1] or f"Slot {slot.slot_id}"
            mod = " ●" if slot.is_modified else ""
            tk.Label(
                row,
                text=f"S{slot.slot_id}: {fname}{mod}",
                bg=self._cp["bg_dark"],
                fg=(self._cp.get("slot_modified", "#f9e2af") if slot.is_modified
                    else self._cp["text_secondary"]),
                font=FONT_SMALL,
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

    def update_palette(self, palette: dict) -> None:
        self._cp = palette

    # ------------------------------------------------------------------
    # Operation selection
    # ------------------------------------------------------------------

    def _on_op_change(self, _event: tk.Event) -> None:
        """Show/hide parameter widgets based on the selected operation."""
        for child in self._param_frame.winfo_children():
            child.destroy()
        op_key = self._get_op_key()
        if op_key in ("resize",):
            tk.Label(
                self._param_frame,
                text="Largeur × Hauteur:",
                bg=self._cp["bg_panel"],
                fg=self._cp["text_secondary"],
                font=FONT_SMALL,
            ).grid(row=0, column=0, sticky="w")
            self._resize_w = tk.Entry(self._param_frame, width=6)
            self._resize_w.insert(0, "800")
            self._resize_w.grid(row=0, column=1, padx=2)
            tk.Label(self._param_frame, text="×",
                     bg=self._cp["bg_panel"], fg=self._cp["text_secondary"],
                     font=FONT_SMALL).grid(row=0, column=2)
            self._resize_h = tk.Entry(self._param_frame, width=6)
            self._resize_h.insert(0, "600")
            self._resize_h.grid(row=0, column=3, padx=2)
        elif op_key in ("export_jpeg", "export_png"):
            tk.Label(
                self._param_frame,
                text="Dossier d'export:",
                bg=self._cp["bg_panel"],
                fg=self._cp["text_secondary"],
                font=FONT_SMALL,
            ).grid(row=0, column=0, sticky="w")
            self._export_dir_var = tk.StringVar(value="")
            tk.Entry(
                self._param_frame,
                textvariable=self._export_dir_var,
                width=22,
            ).grid(row=0, column=1, padx=2)
            tk.Button(
                self._param_frame,
                text="…",
                command=self._pick_export_dir,
                relief="flat",
                cursor="hand2",
            ).grid(row=0, column=2)
        elif op_key == "assign_label":
            tk.Label(
                self._param_frame,
                text="Étiquette:",
                bg=self._cp["bg_panel"],
                fg=self._cp["text_secondary"],
                font=FONT_SMALL,
            ).grid(row=0, column=0, sticky="w")
            self._label_var = tk.StringVar(value="")
            tk.Entry(
                self._param_frame,
                textvariable=self._label_var,
                width=18,
            ).grid(row=0, column=1, padx=2)

    def _pick_export_dir(self) -> None:
        d = filedialog.askdirectory(title="Dossier d'export")
        if d:
            self._export_dir_var.set(d)

    def _get_op_key(self) -> Optional[str]:
        label = self._op_var.get()
        for lbl, key in self._OPERATIONS:
            if lbl == label:
                return key
        return None

    # ------------------------------------------------------------------
    # Batch execution
    # ------------------------------------------------------------------

    def _on_select_all(self) -> None:
        val = self._select_all_var.get()
        for var in self._check_vars.values():
            var.set(val)

    def _get_selected_ids(self) -> list[int]:
        return [sid for sid, var in self._check_vars.items() if var.get()]

    def _run_batch(self) -> None:
        """Start batch processing in a background thread."""
        if self._running:
            return
        op_key = self._get_op_key()
        if op_key is None:
            messagebox.showwarning("Lot", "Veuillez sélectionner une opération.")
            return
        selected = self._get_selected_ids()
        if not selected:
            messagebox.showwarning("Lot", "Aucun slot sélectionné.")
            return

        self._running = True
        self._btn_run.configure(state="disabled")
        self._progress["maximum"] = len(selected)
        self._progress["value"] = 0
        self._clear_log()

        params = self._collect_params(op_key)
        thread = threading.Thread(
            target=self._batch_worker,
            args=(selected, op_key, params),
            daemon=True,
        )
        thread.start()

    def _collect_params(self, op_key: str) -> dict:
        """Collect any parameters needed by the chosen operation."""
        params: dict = {}
        try:
            if op_key == "resize":
                params["w"] = int(getattr(self, "_resize_w", None).get() or 800)
                params["h"] = int(getattr(self, "_resize_h", None).get() or 600)
            elif op_key in ("export_jpeg", "export_png"):
                params["dir"] = getattr(self, "_export_dir_var", tk.StringVar()).get()
            elif op_key == "assign_label":
                params["label"] = getattr(self, "_label_var", tk.StringVar()).get()
        except (AttributeError, ValueError):
            pass
        return params

    def _batch_worker(
        self,
        slot_ids: list[int],
        op_key: str,
        params: dict,
    ) -> None:
        """Worker: run the selected operation on each slot and report back."""
        for idx, sid in enumerate(slot_ids):
            slot = self._sm.get_slot(sid)
            if slot is None or slot.pil_image is None:
                self.after(0, self._log, f"Slot {sid}: aucune image — ignoré\n")
                continue
            try:
                result_img = self._apply_op(slot.pil_image, op_key, params, slot)
                if result_img is not None:
                    self._sm.push_state(sid, slot.pil_image)
                    self._sm.set_image(sid, result_img)
                    self._sm.mark_modified(sid)
                    cb = self._cb.get("refresh_slot_after_batch")
                    if cb:
                        self.after(0, cb, sid)
                self.after(0, self._log, f"Slot {sid}: ✓ opération appliquée\n")
            except Exception as exc:  # noqa: BLE001
                self.after(0, self._log, f"Slot {sid}: ✗ {exc}\n")
            self.after(0, self._progress.step, 1)

        self.after(0, self._on_batch_done)

    def _apply_op(self, image, op_key: str, params: dict, slot) -> Optional[object]:
        """Map op_key to the actual image processing function."""
        import os
        op_map = {
            "grayscale":      lambda img: ip.apply_grayscale(img),
            "blur":           lambda img: ip.apply_blur(img),
            "sharpen":        lambda img: ip.apply_sharpen(img),
            "autocontrast":   lambda img: ip.apply_autocontrast(img),
            "equalize":       lambda img: ip.apply_equalize(img),
            "denoise":        lambda img: ip.apply_denoise(img),
            "edge_detect":    lambda img: ip.apply_edge_detect(img),
            "emboss":         lambda img: ip.apply_emboss(img),
            "posterize":      lambda img: ip.apply_posterize(img),
            "solarize":       lambda img: ip.apply_solarize(img),
            "rotate90":       lambda img: img.rotate(90, expand=True),
        }
        if op_key in op_map:
            return op_map[op_key](image)

        if op_key == "resize":
            w = params.get("w", 800)
            h = params.get("h", 600)
            return ip.resize_image(image, w, h)

        if op_key in ("export_jpeg", "export_png"):
            export_dir = params.get("dir", "")
            if not export_dir or not os.path.isdir(export_dir):
                raise ValueError("Dossier d'export invalide.")
            ext = ".jpg" if op_key == "export_jpeg" else ".png"
            basename = os.path.splitext(os.path.basename(slot.path))[0] or f"slot_{slot.slot_id}"
            out_path = os.path.join(export_dir, basename + ext)
            if op_key == "export_jpeg":
                image.convert("RGB").save(out_path, "JPEG", quality=92)
            else:
                image.save(out_path, "PNG")
            return None  # no image replacement needed

        if op_key == "assign_label":
            label = params.get("label", "")
            if label:
                slot.class_label = label
            return None

        if op_key == "copy_annotation":
            # Copy annotation from slot 1 to this slot
            slot1 = self._sm.get_slot(1)
            if slot1 is not None:
                slot.annotation = dict(slot1.annotation)
            return None

        if op_key == "save_all":
            cb = self._cb.get("save_all")
            if cb:
                self.after(0, cb)
            return None

        return None

    def _on_batch_done(self) -> None:
        """Called on the main thread when the batch finishes."""
        self._running = False
        self._btn_run.configure(state="normal")
        self._log("— Terminé —\n")

    # ------------------------------------------------------------------
    # Log helpers
    # ------------------------------------------------------------------

    def _log(self, message: str) -> None:
        """Append *message* to the result log."""
        self._log_text.configure(state="normal")
        self._log_text.insert("end", message)
        self._log_text.see("end")
        self._log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")
