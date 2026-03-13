"""
menu_bar.py — Application menu bar for TkImage Studio v2.0.
Adds: Affichage (layout modes), extended Filtres, new Fichier items
(recent files submenu, export gallery, batch rename, HTML report),
and fixes the update_callbacks bug (was deleting menu items in a loop).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Callable


class MenuBar(tk.Menu):
    """Top-level menu bar.

    Parameters
    ----------
    master : tk.Tk
        The root window.
    callbacks : dict[str, Callable]
        A mapping from callback key to callable.
    """

    def __init__(self, master: tk.Tk, callbacks: dict[str, Callable]) -> None:
        super().__init__(master, tearoff=False)
        self._cb    = callbacks
        self._recent_menu: tk.Menu | None = None
        self._build_menus()

    # ------------------------------------------------------------------
    # Menu construction
    # ------------------------------------------------------------------

    def _build_menus(self) -> None:
        self._build_file_menu()
        self._build_edit_menu()
        self._build_filters_menu()
        self._build_segmentation_menu()
        self._build_viz3d_menu()
        self._build_view_menu()
        self._build_batch_menu()
        self._build_tools_menu()
        self._build_about_menu()

    def _c(self, key: str) -> Callable:
        """Safely retrieve a callback; falls back to a no-op if missing."""
        return self._cb.get(key, lambda *a, **kw: None)

    # ── Fichier ────────────────────────────────────────────────────────
    def _build_file_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)

        menu.add_command(
            label="Ouvrir une image…",
            accelerator="Ctrl+O",
            command=self._c("open_image"),
        )
        menu.add_command(
            label="Ouvrir dans un nouveau slot…",
            accelerator="Ctrl+N",
            command=self._c("open_new_slot"),
        )
        menu.add_command(
            label="Ouvrir un dossier…",
            accelerator="Ctrl+Shift+O",
            command=self._c("open_folder"),
        )
        menu.add_command(
            label="Coller depuis le presse-papiers",
            accelerator="Ctrl+V",
            command=self._c("paste_clipboard"),
        )

        # Recent files sub-menu
        self._recent_menu = tk.Menu(menu, tearoff=False)
        menu.add_cascade(label="Fichiers récents", menu=self._recent_menu)
        self._recent_menu.add_command(
            label="(aucun fichier récent)",
            state="disabled",
            command=lambda: None,
        )

        menu.add_separator()
        menu.add_command(
            label="Enregistrer",
            accelerator="Ctrl+S",
            command=self._c("save"),
        )
        menu.add_command(
            label="Enregistrer sous…",
            accelerator="Ctrl+Shift+S",
            command=self._c("save_as"),
        )
        menu.add_command(
            label="Enregistrer tout",
            accelerator="Ctrl+Shift+A",
            command=self._c("save_all"),
        )
        menu.add_separator()
        menu.add_command(
            label="Exporter les annotations…",
            command=self._c("export_annotations"),
        )
        menu.add_command(
            label="Exporter planche contact…",
            command=self._c("export_gallery"),
        )
        menu.add_command(
            label="Exporter rapport HTML…",
            command=self._c("export_html_report"),
        )
        menu.add_separator()
        menu.add_command(
            label="Renommage par lot…",
            command=self._c("batch_rename"),
        )
        menu.add_separator()
        menu.add_command(
            label="Quitter",
            accelerator="Alt+F4",
            command=self._c("quit"),
        )
        self.add_cascade(label="Fichier", menu=menu)

    # ── Édition ────────────────────────────────────────────────────────
    def _build_edit_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(
            label="Annuler",
            accelerator="Ctrl+Z",
            command=self._c("undo"),
        )
        menu.add_command(
            label="Rétablir",
            accelerator="Ctrl+Y",
            command=self._c("redo"),
        )
        menu.add_separator()
        menu.add_command(
            label="Supprimer de la session",
            accelerator="Suppr",
            command=self._c("delete_from_session"),
        )
        menu.add_command(
            label="Réinitialiser l'image",
            command=self._c("reset_image"),
        )
        menu.add_separator()
        menu.add_command(
            label="Copier annotation image précédente",
            command=self._c("copy_annotation_from_prev"),
        )
        menu.add_separator()
        menu.add_command(
            label="Découper en tuiles…",
            command=self._c("split_image"),
        )
        self.add_cascade(label="Édition", menu=menu)

    # ── Filtres ────────────────────────────────────────────────────────
    def _build_filters_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)

        # Basic
        menu.add_command(label="Niveaux de gris",      command=self._c("grayscale"))
        menu.add_command(label="Flou gaussien",         command=self._c("blur"))
        menu.add_command(label="Netteté",               command=self._c("sharpen"))
        menu.add_command(label="Contraste",             command=self._c("contrast"))
        menu.add_command(label="Luminosité",            command=self._c("brightness"))
        menu.add_command(label="Inverser les couleurs", command=self._c("invert"))
        menu.add_command(label="Autocontraste",         command=self._c("autocontrast"))
        menu.add_separator()

        # New in v2.0
        menu.add_command(label="Égaliser l'histogramme",command=self._c("equalize"))
        menu.add_command(label="Débruitage",             command=self._c("denoise"))
        menu.add_command(label="Détecter les contours",  command=self._c("edge_detect"))
        menu.add_command(label="Embossage",              command=self._c("emboss"))
        menu.add_command(label="Postérisation",          command=self._c("posterize"))
        menu.add_command(label="Solarisation",           command=self._c("solarize"))

        self.add_cascade(label="Filtres", menu=menu)

    # ── Segmentation ───────────────────────────────────────────────────
    def _build_segmentation_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label="Seuillage",          command=self._c("threshold"))
        menu.add_command(label="Masque binaire",     command=self._c("binary_mask"))
        menu.add_command(label="Extraire la ROI",    command=self._c("extract_roi"))
        self.add_cascade(label="Segmentation", menu=menu)

    # ── Visualisation 3D ───────────────────────────────────────────────
    def _build_viz3d_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label="Carte simulée",       command=self._c("simulated_map"))
        menu.add_command(label="Surface d'intensité", command=self._c("intensity_surface"))
        menu.add_command(label="Pile de tranches",    command=self._c("slice_stack"))
        self.add_cascade(label="Visualisation 3D", menu=menu)

    # ── Affichage ──────────────────────────────────────────────────────
    def _build_view_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)

        # Layout modes
        menu.add_command(label="Vue simple (1 image)", command=self._c("layout_single"))
        menu.add_command(label="Vue 2×1",              command=self._c("layout_2x1"))
        menu.add_command(label="Vue 2×2",              command=self._c("layout_2x2"))
        menu.add_command(label="Vue 3×2",              command=self._c("layout_3x2"))
        menu.add_command(label="Comparaison",          command=self._c("layout_compare"))
        menu.add_separator()

        # Panels
        menu.add_command(label="Panneau IA",            command=self._c("toggle_right_panel"))
        menu.add_command(label="Métadonnées",           command=self._c("toggle_metadata_panel"))
        menu.add_command(label="Traitement par lot",    command=self._c("toggle_batch_panel"))
        menu.add_separator()

        # Zoom
        menu.add_command(
            label="Zoom avant  (+)",
            accelerator="+",
            command=self._c("zoom_in"),
        )
        menu.add_command(
            label="Zoom arrière  (-)",
            accelerator="-",
            command=self._c("zoom_out"),
        )
        menu.add_command(
            label="Ajuster à la fenêtre  (F)",
            accelerator="F",
            command=self._c("fit"),
        )
        menu.add_command(
            label="Taille originale (1:1)  (0)",
            accelerator="0",
            command=self._c("original_size"),
        )
        menu.add_separator()

        # Theme
        menu.add_command(label="Thème clair / sombre", command=self._c("toggle_theme"))

        self.add_cascade(label="Affichage", menu=menu)

    # ── Lot ────────────────────────────────────────────────────────────
    def _build_batch_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(
            label="Ouvrir dans un nouveau slot…",
            command=self._c("open_new_slot"),
        )
        menu.add_command(
            label="Fermer le slot actif  (Ctrl+W)",
            command=self._c("close_active_slot"),
        )
        menu.add_command(
            label="Slot suivant  (Ctrl+Tab)",
            command=self._c("next_slot"),
        )
        menu.add_command(
            label="Slot précédent",
            command=self._c("prev_slot"),
        )
        menu.add_separator()
        menu.add_command(
            label="Panneau traitement par lot",
            command=self._c("toggle_batch_panel"),
        )
        self.add_cascade(label="Lot", menu=menu)

    # ── Outils ─────────────────────────────────────────────────────────
    def _build_tools_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)

        # ── Export sous-menu ──
        export_menu = tk.Menu(menu, tearoff=False)
        _formats = [
            ("COCO JSON",       "export_coco"),
            ("YOLO TXT",        "export_yolo"),
            ("Pascal VOC XML",  "export_pascal_voc"),
            ("CSV",             "export_csv"),
            ("HuggingFace Dataset", "export_huggingface"),
            ("TFRecord",        "export_tfrecord"),
        ]
        for label, key in _formats:
            export_menu.add_command(
                label=f"Exporter {label}…",
                command=self._c(key),
            )
        menu.add_cascade(label="Exporter le dataset", menu=export_menu)
        menu.add_separator()

        # ── Annotation & Révision ──
        menu.add_command(
            label="File de révision…",
            command=self._c("show_review_queue"),
        )
        menu.add_command(
            label="Santé du dataset…",
            command=self._c("show_dataset_health"),
        )
        menu.add_separator()

        # ── Pipeline Studio ──
        menu.add_command(
            label="Pipeline Studio…",
            command=self._c("show_pipeline_studio"),
        )
        menu.add_command(
            label="Exécuter un pipeline…",
            command=self._c("show_pipeline_run"),
        )
        menu.add_separator()

        # ── Review Studio ──
        menu.add_command(
            label="Review Studio…",
            command=self._c("show_review_studio"),
        )

        self.add_cascade(label="Outils", menu=menu)

    # ── À propos ───────────────────────────────────────────────────────
    def _build_about_menu(self) -> None:
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(
            label="Voir les logs…",
            command=self._c("show_log_viewer"),
        )
        menu.add_separator()
        menu.add_command(
            label="À propos de TkImage Studio…",
            command=self._c("show_about"),
        )
        self.add_cascade(label="?", menu=menu)

    # ------------------------------------------------------------------
    # Dynamic update helpers
    # ------------------------------------------------------------------

    def update_callbacks(self, callbacks: dict[str, Callable]) -> None:
        """Replace the callback dict and rebuild all menus.

        Bug-fixed: original code used a loop `for i in range(end+1): self.delete(0)`
        which would fail as the index shrinks during iteration.
        """
        self._cb = callbacks
        # Remove all cascades, then rebuild — safe and simple
        self.delete(0, "end")
        self._build_menus()

    def update_recent_files(self, paths: list[str]) -> None:
        """Rebuild the recent files sub-menu from *paths*."""
        if self._recent_menu is None:
            return
        self._recent_menu.delete(0, "end")
        if not paths:
            self._recent_menu.add_command(
                label="(aucun fichier récent)",
                state="disabled",
                command=lambda: None,
            )
            return
        open_cb = self._cb.get("open_recent", None)
        for path in paths:
            label = path if len(path) <= 60 else "…" + path[-58:]
            self._recent_menu.add_command(
                label=label,
                command=(lambda p=path: open_cb(p)) if open_cb else lambda: None,
            )
