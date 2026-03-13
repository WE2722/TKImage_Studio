"""
right_panel.py — Multi-mode side panel for TkImage Studio v2.0.

Three tabs:
  Tab 1 — IA         : LLM API assistant (original panel, unchanged).
  Tab 2 — Annotation : Multi-line description + char counter, star rating
                       widget, tag chips, class combo-box, auto-save.
  Tab 3 — Métadonnées: Scrollable EXIF / PIL info table + "Copy all" button.
"""

from __future__ import annotations

import json
import os
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Optional

from src.utils.constants import (
    ANNOTATION_TEMPLATES_PATH,
    API_CONFIG_PATH,
    API_TIMEOUT,
    AUTOSAVE_DEBOUNCE_MS,
    COLOR_PALETTE,
    FONT_BOLD,
    FONT_MONO,
    FONT_SMALL,
    FONT_UI,
)


_TASKS: list[tuple[str, str]] = [
    ("describe",   "Décrire l'image"),
    ("transforms", "Suggérer des transformations"),
    ("code",       "Générer du code de prétraitement"),
    ("class",      "Suggérer une classe"),
    ("batch",      "Stratégie batch ML"),
]

_TASK_PROMPTS: dict[str, str] = {
    "describe":   "Décris en détail le contenu de cette image.",
    "transforms": "Quelles transformations de prétraitement recommandes-tu pour cette image destinée à l'entraînement d'un modèle ML ?",
    "code":       "Génère du code Python (Pillow) pour prétraiter cette image pour le ML.",
    "class":      "Propose une classe ou étiquette appropriée pour cette image dans un dataset ML.",
    "batch":      "Suggère une stratégie de traitement par lot pour un dataset contenant ce type d'images.",
}


class RightPanel(tk.Frame):
    """Tabbed side panel: IA / Annotation / Métadonnées.

    Parameters
    ----------
    master : tk.Widget
        Parent widget.
    on_annotation_save : Callable[[dict], None] | None
        Called with the annotation dict whenever the user saves (debounced).
    on_label_change : Callable[[str], None] | None
        Called when the class combobox value changes.
    classes : list[str] | None
        Initial list of class names for the combobox.
    color_palette : dict | None
        Override for theme switching.
    """

    def __init__(
        self,
        master: tk.Widget,
        on_annotation_save: Optional[Callable[[dict], None]] = None,
        on_label_change: Optional[Callable[[str], None]] = None,
        classes: Optional[list[str]] = None,
        color_palette: Optional[dict] = None,
    ) -> None:
        self._cp = color_palette or COLOR_PALETTE
        super().__init__(
            master,
            bg=self._cp["bg_panel"],
            width=300,
            relief="flat",
        )
        self.pack_propagate(False)
        self._config: dict              = self._load_config()
        self._current_image_path: str   = ""
        self._on_ann_save               = on_annotation_save
        self._on_label_change           = on_label_change
        self._classes                   = classes or []
        self._tags: list[str]           = []
        self._autosave_id: str | None   = None    # after() id for debounce
        self._metadata: dict            = {}
        self._build()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show(self) -> None:
        self.lift()

    def hide(self) -> None:
        self.grid_remove()

    def set_current_image(self, path: str) -> None:
        """Inform the panel which image is currently active."""
        self._current_image_path = path

    def load_annotation(self, annotation: dict) -> None:
        """Populate annotation fields from a stored annotation dict."""
        desc  = annotation.get("description", "")
        note  = int(annotation.get("note", 0))
        tags  = annotation.get("tags", [])
        label = annotation.get("class_label", "")

        self._desc_text.delete("1.0", "end")
        self._desc_text.insert("1.0", desc)
        self._set_star_rating(note)
        self._tags = list(tags)
        self._refresh_tag_chips()
        self._class_var.set(label)
        self._update_char_counter()

    def load_classes(self, classes: list[str]) -> None:
        """Update the class combobox values."""
        self._classes = classes
        self._class_combo.configure(values=classes)

    def load_metadata(self, metadata: dict) -> None:
        """Populate the metadata tab with EXIF / PIL info."""
        self._metadata = metadata
        self._refresh_metadata_table()

    def update_palette(self, palette: dict) -> None:
        """Apply a new color palette (theme switch)."""
        self._cp = palette

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build(self) -> None:
        cp = self._cp
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=2, pady=2)

        # Style
        style = ttk.Style(self)
        style.configure("TNotebook", background=cp["bg_panel"])
        style.configure("TNotebook.Tab", background=cp["bg_medium"],
                        foreground=cp["text_secondary"], padding=[8, 4])
        style.map("TNotebook.Tab",
                  background=[("selected", cp["accent"])],
                  foreground=[("selected", "#ffffff")])

        # ── Tab 1: IA ──────────────────────────────────────────────────
        tab_ai = tk.Frame(notebook, bg=cp["bg_panel"])
        notebook.add(tab_ai, text="  IA  ")
        self._build_ai_tab(tab_ai, cp)

        # ── Tab 2: Annotation ──────────────────────────────────────────
        tab_ann = tk.Frame(notebook, bg=cp["bg_panel"])
        notebook.add(tab_ann, text=" Ann. ")
        self._build_annotation_tab(tab_ann, cp)

        # ── Tab 3: Métadonnées ─────────────────────────────────────────
        tab_meta = tk.Frame(notebook, bg=cp["bg_panel"])
        notebook.add(tab_meta, text=" Meta ")
        self._build_metadata_tab(tab_meta, cp)

    # ── AI tab ─────────────────────────────────────────────────────────

    def _build_ai_tab(self, parent: tk.Frame, cp: dict) -> None:
        pad = {"padx": 8, "pady": 4}

        tk.Label(
            parent,
            text="⚙  Panneau IA",
            bg=cp["bg_panel"],
            fg=cp["text_primary"],
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill="x", **pad)

        ttk.Separator(parent, orient="horizontal").pack(fill="x", padx=8, pady=2)
        self._build_api_config(parent, cp, pad)
        ttk.Separator(parent, orient="horizontal").pack(fill="x", padx=8, pady=2)
        self._build_task_selector(parent, cp, pad)

        tk.Label(
            parent, text="Prompt :",
            bg=cp["bg_panel"], fg=cp["text_secondary"],
            font=FONT_SMALL, anchor="w",
        ).pack(fill="x", padx=8, pady=(4, 0))

        self._prompt_text = tk.Text(
            parent, height=5,
            bg=cp["bg_medium"], fg=cp["text_primary"],
            insertbackground=cp["text_primary"],
            relief="flat", font=FONT_SMALL, wrap="word",
        )
        self._prompt_text.pack(fill="x", padx=8)

        self._generate_btn = tk.Button(
            parent,
            text="▶  Générer",
            bg=cp["accent"], fg="white",
            activebackground=cp["accent_hover"],
            relief="flat", font=FONT_UI,
            cursor="hand2",
            command=self._on_generate,
        )
        self._generate_btn.pack(fill="x", padx=8, pady=6)

        tk.Label(
            parent, text="Réponse :",
            bg=cp["bg_panel"], fg=cp["text_secondary"],
            font=FONT_SMALL, anchor="w",
        ).pack(fill="x", padx=8, pady=(4, 0))

        resp_frame = tk.Frame(parent, bg=cp["bg_panel"])
        resp_frame.pack(fill="both", expand=True, padx=8)
        resp_frame.rowconfigure(0, weight=1)
        resp_frame.columnconfigure(0, weight=1)

        self._response_text = tk.Text(
            resp_frame,
            bg=cp["bg_medium"], fg=cp["text_primary"],
            insertbackground=cp["text_primary"],
            relief="flat", font=FONT_MONO, wrap="word",
            state="disabled",
        )
        resp_scroll = ttk.Scrollbar(resp_frame, command=self._response_text.yview)
        self._response_text.configure(yscrollcommand=resp_scroll.set)
        self._response_text.grid(row=0, column=0, sticky="nsew")
        resp_scroll.grid(row=0, column=1, sticky="ns")

        btn_frame = tk.Frame(parent, bg=cp["bg_panel"])
        btn_frame.pack(fill="x", padx=8, pady=4)
        tk.Button(
            btn_frame, text="📋 Copier",
            bg=cp["bg_light"], fg=cp["text_primary"],
            activebackground=cp["border"],
            relief="flat", font=FONT_SMALL, cursor="hand2",
            command=self._copy_response,
        ).pack(side="left", expand=True, fill="x", padx=(0, 2))
        tk.Button(
            btn_frame, text="💾 Config",
            bg=cp["bg_light"], fg=cp["text_primary"],
            activebackground=cp["border"],
            relief="flat", font=FONT_SMALL, cursor="hand2",
            command=self._save_config,
        ).pack(side="left", expand=True, fill="x", padx=(2, 0))

        self._on_task_change()

    def _build_api_config(self, parent: tk.Frame, cp: dict, pad: dict) -> None:
        tk.Label(
            parent, text="Configuration API",
            bg=cp["bg_panel"], fg=cp["text_primary"],
            font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x", padx=8, pady=(4, 0))

        tk.Label(parent, text="Fournisseur :", bg=cp["bg_panel"],
                 fg=cp["text_secondary"], font=FONT_SMALL, anchor="w",
                 ).pack(fill="x", padx=8)
        self._provider_var = tk.StringVar(value=self._config.get("provider", "openai"))
        ttk.Combobox(parent, textvariable=self._provider_var,
                     values=["openai", "anthropic", "mistral", "custom"],
                     state="readonly", font=FONT_SMALL,
                     ).pack(fill="x", padx=8, pady=(0, 4))

        for label, attr, cfg_key, show in (
            ("URL API :",   "_url_var",   "api_url",  ""),
            ("Clé API :",   "_key_var",   "api_key",  "•"),
            ("Modèle :",    "_model_var", "model",    ""),
        ):
            tk.Label(parent, text=label, bg=cp["bg_panel"],
                     fg=cp["text_secondary"], font=FONT_SMALL, anchor="w",
                     ).pack(fill="x", padx=8)
            var = tk.StringVar(value=self._config.get(cfg_key, ""))
            setattr(self, attr, var)
            kw: dict = {}
            if show:
                kw["show"] = show
            tk.Entry(parent, textvariable=var,
                     bg=cp["bg_medium"], fg=cp["text_primary"],
                     insertbackground=cp["text_primary"],
                     relief="flat", font=FONT_SMALL, **kw,
                     ).pack(fill="x", padx=8, pady=(0, 4))

    def _build_task_selector(self, parent: tk.Frame, cp: dict, pad: dict) -> None:
        tk.Label(parent, text="Tâche :", bg=cp["bg_panel"],
                 fg=cp["text_primary"], font=("Segoe UI", 9, "bold"), anchor="w",
                 ).pack(fill="x", padx=8, pady=(4, 0))
        self._task_var = tk.StringVar(value="describe")
        for key, label in _TASKS:
            tk.Radiobutton(
                parent, text=label,
                variable=self._task_var, value=key,
                bg=cp["bg_panel"], fg=cp["text_secondary"],
                activebackground=cp["bg_panel"],
                selectcolor=cp["bg_medium"],
                font=FONT_SMALL, command=self._on_task_change,
            ).pack(anchor="w", padx=12)

    # ── Annotation tab ─────────────────────────────────────────────────

    def _build_annotation_tab(self, parent: tk.Frame, cp: dict) -> None:
        canvas = tk.Canvas(parent, bg=cp["bg_panel"], highlightthickness=0)
        scroll = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        inner = tk.Frame(canvas, bg=cp["bg_panel"])
        canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))

        # Description
        tk.Label(inner, text="Description :", bg=cp["bg_panel"],
                 fg=cp["text_secondary"], font=FONT_SMALL, anchor="w"
                 ).pack(fill="x", padx=8, pady=(8, 0))
        self._desc_text = tk.Text(
            inner, height=5,
            bg=cp["bg_medium"], fg=cp["text_primary"],
            insertbackground=cp["text_primary"],
            relief="flat", font=FONT_SMALL, wrap="word",
        )
        self._desc_text.pack(fill="x", padx=8)
        self._desc_text.bind("<KeyRelease>", self._on_desc_key)

        self._char_lbl = tk.Label(
            inner, text="0 car.",
            bg=cp["bg_panel"], fg=cp["text_muted"],
            font=("Segoe UI", 7), anchor="e",
        )
        self._char_lbl.pack(fill="x", padx=8)

        # Star rating
        tk.Label(inner, text="Note :", bg=cp["bg_panel"],
                 fg=cp["text_secondary"], font=FONT_SMALL, anchor="w"
                 ).pack(fill="x", padx=8, pady=(6, 0))
        self._star_frame = tk.Frame(inner, bg=cp["bg_panel"])
        self._star_frame.pack(fill="x", padx=8, pady=(0, 4))
        self._star_btns: list[tk.Label] = []
        self._star_rating = tk.IntVar(value=0)
        for i in range(1, 6):
            lbl = tk.Label(
                self._star_frame, text="☆",
                bg=cp["bg_panel"], fg=cp["warning"],
                font=("Segoe UI", 16),
                cursor="hand2",
            )
            lbl.pack(side="left")
            lbl.bind("<Button-1>", lambda e, n=i: self._set_star_rating(n))
            self._star_btns.append(lbl)

        # Tags
        tk.Label(inner, text="Tags :", bg=cp["bg_panel"],
                 fg=cp["text_secondary"], font=FONT_SMALL, anchor="w"
                 ).pack(fill="x", padx=8, pady=(6, 0))
        tag_input_row = tk.Frame(inner, bg=cp["bg_panel"])
        tag_input_row.pack(fill="x", padx=8)
        self._tag_entry = tk.Entry(
            tag_input_row,
            bg=cp["bg_medium"], fg=cp["text_primary"],
            insertbackground=cp["text_primary"],
            relief="flat", font=FONT_SMALL,
        )
        self._tag_entry.pack(side="left", fill="x", expand=True)
        self._tag_entry.bind("<Return>", self._on_tag_enter)
        tk.Button(
            tag_input_row, text="+",
            bg=cp["accent"], fg="white",
            relief="flat", font=FONT_BOLD,
            cursor="hand2",
            command=self._on_add_tag,
        ).pack(side="left", padx=(4, 0))

        self._chips_frame = tk.Frame(inner, bg=cp["bg_panel"])
        self._chips_frame.pack(fill="x", padx=8, pady=(2, 4))

        # Class label
        tk.Label(inner, text="Classe :", bg=cp["bg_panel"],
                 fg=cp["text_secondary"], font=FONT_SMALL, anchor="w"
                 ).pack(fill="x", padx=8, pady=(6, 0))
        self._class_var = tk.StringVar(value="")
        self._class_combo = ttk.Combobox(
            inner,
            textvariable=self._class_var,
            values=self._classes,
            font=FONT_SMALL,
        )
        self._class_combo.pack(fill="x", padx=8, pady=(0, 8))
        self._class_combo.bind("<<ComboboxSelected>>", self._on_class_selected)
        self._class_combo.bind("<Return>", self._on_class_selected)

        # Save button
        tk.Button(
            inner, text="💾 Enregistrer annotation",
            bg=cp["accent"], fg="white",
            activebackground=cp["accent_hover"],
            relief="flat", font=FONT_BOLD,
            cursor="hand2",
            command=self._save_annotation_now,
        ).pack(fill="x", padx=8, pady=(8, 2))

        # Template buttons row
        tpl_row = tk.Frame(inner, bg=cp["bg_panel"])
        tpl_row.pack(fill="x", padx=8, pady=(0, 6))
        tk.Button(
            tpl_row, text="📥 Charger modèle",
            bg=cp["bg_light"], fg=cp["text_primary"],
            activebackground=cp["border"],
            relief="flat", font=FONT_SMALL,
            cursor="hand2",
            command=self._load_template,
        ).pack(side="left", fill="x", expand=True, padx=(0, 2))
        tk.Button(
            tpl_row, text="📤 Sauver modèle",
            bg=cp["bg_light"], fg=cp["text_primary"],
            activebackground=cp["border"],
            relief="flat", font=FONT_SMALL,
            cursor="hand2",
            command=self._save_template,
        ).pack(side="left", fill="x", expand=True, padx=(2, 0))

    # ── Metadata tab ───────────────────────────────────────────────────

    def _build_metadata_tab(self, parent: tk.Frame, cp: dict) -> None:
        btn_row = tk.Frame(parent, bg=cp["bg_panel"])
        btn_row.pack(fill="x", padx=8, pady=4)

        tk.Label(btn_row, text="📋 Métadonnées EXIF / PIL",
                 bg=cp["bg_panel"], fg=cp["text_primary"],
                 font=FONT_BOLD, anchor="w",
                 ).pack(side="left")
        tk.Button(
            btn_row, text="Copier tout",
            bg=cp["bg_medium"], fg=cp["text_primary"],
            relief="flat", font=FONT_SMALL, cursor="hand2",
            command=self._copy_metadata,
        ).pack(side="right")

        # Scrollable table
        frame = tk.Frame(parent, bg=cp["bg_panel"])
        frame.pack(fill="both", expand=True, padx=4, pady=4)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)

        self._meta_text = tk.Text(
            frame,
            bg=cp["bg_medium"],
            fg=cp["text_primary"],
            insertbackground=cp["text_primary"],
            relief="flat",
            font=FONT_MONO,
            state="disabled",
            wrap="none",
        )
        xs = ttk.Scrollbar(frame, orient="horizontal",
                           command=self._meta_text.xview)
        ys = ttk.Scrollbar(frame, orient="vertical",
                           command=self._meta_text.yview)
        self._meta_text.configure(
            xscrollcommand=xs.set, yscrollcommand=ys.set
        )
        self._meta_text.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")

    # ------------------------------------------------------------------
    # Annotation helpers
    # ------------------------------------------------------------------

    def _on_desc_key(self, _event: tk.Event) -> None:
        self._update_char_counter()
        self._schedule_autosave()

    def _update_char_counter(self) -> None:
        n = len(self._desc_text.get("1.0", "end").strip())
        self._char_lbl.configure(text=f"{n} car.")

    def _set_star_rating(self, n: int) -> None:
        self._star_rating.set(n)
        for i, lbl in enumerate(self._star_btns):
            lbl.configure(text="★" if i < n else "☆")
        self._schedule_autosave()

    def _on_tag_enter(self, _event: tk.Event) -> None:
        self._on_add_tag()

    def _on_add_tag(self) -> None:
        tag = self._tag_entry.get().strip()
        if tag and tag not in self._tags:
            self._tags.append(tag)
            self._refresh_tag_chips()
            self._tag_entry.delete(0, "end")
            self._schedule_autosave()

    def _remove_tag(self, tag: str) -> None:
        if tag in self._tags:
            self._tags.remove(tag)
            self._refresh_tag_chips()
            self._schedule_autosave()

    def _refresh_tag_chips(self) -> None:
        cp = self._cp
        for child in self._chips_frame.winfo_children():
            child.destroy()
        for tag in self._tags:
            chip = tk.Frame(
                self._chips_frame,
                bg=cp["accent"],
                relief="flat",
            )
            chip.pack(side="left", padx=(0, 4), pady=2)
            tk.Label(
                chip, text=tag + " ",
                bg=cp["accent"], fg="#ffffff",
                font=FONT_SMALL,
            ).pack(side="left", padx=4)
            tk.Button(
                chip, text="×",
                bg=cp["accent"], fg="#ffffff",
                activebackground=cp["error"],
                relief="flat", font=("Segoe UI", 8),
                cursor="hand2",
                command=lambda t=tag: self._remove_tag(t),
            ).pack(side="left")

    def _on_class_selected(self, _event: tk.Event | None = None) -> None:
        label = self._class_var.get().strip()
        if label and self._on_label_change:
            self._on_label_change(label)
        self._schedule_autosave()

    def _schedule_autosave(self) -> None:
        """Debounce auto-save: resets the timer on every keystroke."""
        if self._autosave_id:
            try:
                self.after_cancel(self._autosave_id)
            except tk.TclError:
                pass
        self._autosave_id = self.after(
            AUTOSAVE_DEBOUNCE_MS, self._save_annotation_now
        )

    def _save_annotation_now(self) -> None:
        """Build annotation dict and call the on_annotation_save callback."""
        self._autosave_id = None
        ann = {
            "description": self._desc_text.get("1.0", "end").strip(),
            "note":        self._star_rating.get(),
            "tags":        list(self._tags),
            "class_label": self._class_var.get().strip(),
        }
        if self._on_ann_save:
            self._on_ann_save(ann)

    # ------------------------------------------------------------------
    # Annotation templates
    # ------------------------------------------------------------------

    def _get_templates_path(self) -> str:
        from src.utils.helpers import get_project_root
        return os.path.join(get_project_root(), ANNOTATION_TEMPLATES_PATH)

    def _load_all_templates(self) -> dict:
        path = self._get_templates_path()
        if not os.path.isfile(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return {}

    def _save_all_templates(self, templates: dict) -> None:
        path = self._get_templates_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(templates, fh, indent=2, ensure_ascii=False)
        except OSError as exc:
            messagebox.showerror("Erreur", f"Impossible de sauvegarder le modèle :\n{exc}")

    def _save_template(self) -> None:
        """Save the current annotation as a named template."""
        from tkinter import simpledialog
        name = simpledialog.askstring(
            "Sauvegarder modèle",
            "Nom du modèle d'annotation :",
            parent=self,
        )
        if not name:
            return
        templates = self._load_all_templates()
        templates[name] = {
            "description": self._desc_text.get("1.0", "end").strip(),
            "note":        self._star_rating.get(),
            "tags":        list(self._tags),
            "class_label": self._class_var.get().strip(),
        }
        self._save_all_templates(templates)
        messagebox.showinfo("Modèle sauvegardé", f"Modèle « {name} » enregistré.")

    def _load_template(self) -> None:
        """Show a dialog to pick and apply a saved annotation template."""
        templates = self._load_all_templates()
        if not templates:
            messagebox.showinfo(
                "Charger modèle",
                "Aucun modèle enregistré.\n"
                "Utilisez « Sauver modèle » pour en créer un.",
            )
            return

        # Simple listbox picker dialog
        cp = self._cp
        dlg = tk.Toplevel(self)
        dlg.title("Charger un modèle d'annotation")
        dlg.resizable(False, False)
        dlg.grab_set()
        dlg.configure(bg=cp["bg_panel"])

        tk.Label(dlg, text="Choisissez un modèle :",
                 bg=cp["bg_panel"], fg=cp["text_primary"],
                 font=FONT_SMALL).pack(padx=12, pady=(12, 4), anchor="w")

        listbox = tk.Listbox(
            dlg, bg=cp["bg_medium"], fg=cp["text_primary"],
            selectbackground=cp["accent"], font=FONT_SMALL,
            width=30, height=8,
        )
        for name in templates:
            listbox.insert("end", name)
        listbox.pack(padx=12, pady=4)

        chosen: list = []

        def _ok() -> None:
            sel = listbox.curselection()
            if sel:
                chosen.append(listbox.get(sel[0]))
            dlg.destroy()

        btn_row = tk.Frame(dlg, bg=cp["bg_panel"])
        btn_row.pack(padx=12, pady=(4, 12))
        tk.Button(btn_row, text="Appliquer", bg=cp["accent"], fg="white",
                  relief="flat", font=FONT_SMALL, cursor="hand2",
                  command=_ok).pack(side="left", padx=4)
        tk.Button(btn_row, text="Annuler", bg=cp["bg_light"],
                  fg=cp["text_primary"], relief="flat",
                  font=FONT_SMALL, cursor="hand2",
                  command=dlg.destroy).pack(side="left", padx=4)

        listbox.bind("<Double-Button-1>", lambda e: _ok())
        self.wait_window(dlg)

        if not chosen:
            return
        ann = templates[chosen[0]]
        self.load_annotation(ann)
        self._schedule_autosave()

    def get_current_annotation(self) -> dict:
        """Return the current annotation dict without saving."""
        return {
            "description": self._desc_text.get("1.0", "end").strip(),
            "note":        self._star_rating.get(),
            "tags":        list(self._tags),
            "class_label": self._class_var.get().strip(),
        }

    # ------------------------------------------------------------------
    # Metadata helpers
    # ------------------------------------------------------------------

    def _refresh_metadata_table(self) -> None:
        self._meta_text.configure(state="normal")
        self._meta_text.delete("1.0", "end")
        for k, v in sorted(self._metadata.items()):
            line = f"{k:<30} {v}\n"
            self._meta_text.insert("end", line)
        self._meta_text.configure(state="disabled")

    def _copy_metadata(self) -> None:
        text = self._meta_text.get("1.0", "end").strip()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)

    # ------------------------------------------------------------------
    # AI tab helpers  (preserved from original)
    # ------------------------------------------------------------------

    def _on_task_change(self) -> None:
        task   = self._task_var.get()
        prompt = _TASK_PROMPTS.get(task, "")
        self._prompt_text.delete("1.0", "end")
        self._prompt_text.insert("1.0", prompt)

    def _on_generate(self) -> None:
        key    = self._key_var.get().strip()
        url    = self._url_var.get().strip()
        model  = self._model_var.get().strip()
        prompt = self._prompt_text.get("1.0", "end").strip()

        if not key:
            messagebox.showwarning("Clé API manquante",
                                   "Veuillez entrer votre clé API.")
            return
        if not url:
            messagebox.showwarning("URL manquante",
                                   "Veuillez entrer une URL d'API.")
            return
        if not prompt:
            messagebox.showwarning("Prompt vide", "Le prompt est vide.")
            return

        self._set_response("⏳ Génération en cours…")
        self._generate_btn.configure(state="disabled")

        full_prompt = prompt
        if self._current_image_path:
            fname = os.path.basename(self._current_image_path)
            full_prompt = f"[Image courante : {fname}]\n\n{prompt}"

        threading.Thread(
            target=self._call_api,
            args=(url, key, model, full_prompt),
            daemon=True,
        ).start()

    def _call_api(self, url: str, key: str, model: str, prompt: str) -> None:
        import requests
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": self._config.get("max_tokens", 1024),
        }
        try:
            resp = requests.post(
                url, headers=headers, json=payload, timeout=API_TIMEOUT
            )
            resp.raise_for_status()
            data = resp.json()
            text = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                or data.get("content", "")
                or str(data)
            )
            self._schedule_set_response(text or "(Réponse vide)")
        except requests.exceptions.Timeout:
            self._schedule_set_response("❌ Délai d'attente dépassé (10 s).")
        except requests.exceptions.ConnectionError:
            self._schedule_set_response("❌ Erreur de connexion.")
        except requests.exceptions.HTTPError as exc:
            self._schedule_set_response(
                f"❌ Erreur HTTP {exc.response.status_code}: {exc}"
            )
        except Exception as exc:  # noqa: BLE001
            self._schedule_set_response(f"❌ Erreur inattendue : {exc}")
        finally:
            self.after(0, lambda: self._generate_btn.configure(state="normal"))

    def _schedule_set_response(self, text: str) -> None:
        self.after(0, lambda: self._set_response(text))

    def _set_response(self, text: str) -> None:
        self._response_text.configure(state="normal")
        self._response_text.delete("1.0", "end")
        self._response_text.insert("1.0", text)
        self._response_text.configure(state="disabled")

    def _copy_response(self) -> None:
        text = self._response_text.get("1.0", "end").strip()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)

    def _save_config(self) -> None:
        cfg = {
            "provider":   self._provider_var.get(),
            "api_url":    self._url_var.get().strip(),
            "model":      self._model_var.get().strip(),
            "max_tokens": self._config.get("max_tokens", 1024),
            "api_key":    self._key_var.get().strip(),
        }
        path = os.path.join(
            os.path.dirname(os.path.dirname(
                os.path.dirname(os.path.abspath(__file__))
            )),
            API_CONFIG_PATH,
        )
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh, indent=2)
            self._config = cfg
            messagebox.showinfo("Configuration sauvegardée",
                                f"Config. sauvegardée dans :\n{path}")
        except OSError as exc:
            messagebox.showerror("Erreur",
                                 f"Impossible de sauvegarder la config :\n{exc}")

    @staticmethod
    def _load_config() -> dict:
        path = os.path.join(
            os.path.dirname(os.path.dirname(
                os.path.dirname(os.path.abspath(__file__))
            )),
            API_CONFIG_PATH,
        )
        defaults: dict = {
            "provider": "openai",
            "api_url":  "https://api.openai.com/v1/chat/completions",
            "model":    "gpt-4o",
            "max_tokens": 1024,
            "api_key":  "",
        }
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            defaults.update(data)
        except (FileNotFoundError, json.JSONDecodeError):
            pass
        return defaults
