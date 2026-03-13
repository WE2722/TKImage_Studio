"""
main_window.py — Root application window for TkImage Studio v2.0.

Architecture
------------
• SlotManager is the single source of truth for all open images/state.
• ImageViewer (single-mode) or LayoutManager (grid/compare modes) fills
  the central content area.
• SlotTabs above the content area lets the user switch between open slots.
• BatchPanel can be toggled in/out at the bottom.
• ConfigManager persists settings between sessions.
"""

from __future__ import annotations

import json
import logging
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from typing import Optional

from PIL import Image

import src.core.image_processor as ip
from src.core.annotation_manager import AnnotationManager
from src.core.classification_manager import ClassificationManager
from src.core.config_manager import ConfigManager
from src.core.file_manager import FileManager
from src.core.image_loader import ImageLoader
from src.core.logger import setup_logging
from src.core.slot_manager import SlotManager
from src.core.stats_manager import StatsManager
from src.core.task_queue import PRIORITY_HIGH, Task, TaskQueue
from src.utils.constants import (
    APP_TITLE,
    COLOR_PALETTE,
    LAYOUT_2X1,
    LAYOUT_2X2,
    LAYOUT_3X2,
    LAYOUT_COMPARE,
    LAYOUT_SINGLE,
    LEFT_TOOLBAR_WIDTH,
    LIGHT_PALETTE,
    MEMORY_GUARD_MB,
    RIGHT_PANEL_WIDTH,
    SESSION_STATE_PATH,
    THEME_DARK,
    THEME_LIGHT,
    VERSION,
    WINDOW_MIN_H,
    WINDOW_MIN_W,
    WINDOW_SIZE,
)
from src.utils.helpers import get_project_root

logger = logging.getLogger(__name__)


class MainWindow(tk.Tk):
    """Top-level Tk window for TkImage Studio v2.0."""

    def __init__(self) -> None:
        super().__init__()
        setup_logging()

        # ── Project root & persistent config ──────────────────────────
        self._project_root: str = get_project_root()
        self._config = ConfigManager()

        # ── Window chrome ──────────────────────────────────────────────
        self.title(f"{APP_TITLE}  v{VERSION}")
        self.geometry(
            self._config.get("window_size", WINDOW_SIZE)
        )
        self.minsize(WINDOW_MIN_W, WINDOW_MIN_H)
        self._current_palette: dict = (
            LIGHT_PALETTE
            if self._config.get("theme") == THEME_LIGHT
            else COLOR_PALETTE
        )
        self.configure(bg=self._current_palette["bg_dark"])

        # ── Core services ──────────────────────────────────────────────
        self._file_manager  = FileManager()
        self._loader        = ImageLoader()
        self._annotator     = AnnotationManager()
        self._classifier    = ClassificationManager()
        self._stats_mgr     = StatsManager()
        self._slot_manager  = SlotManager(on_change=self._on_slot_change)

        # ── App state ──────────────────────────────────────────────────
        self._layout_mode: str          = self._config.get(
            "layout_mode", LAYOUT_SINGLE
        )
        self._right_panel_visible: bool = False
        self._batch_panel_visible: bool = False
        self._crop_mode_active: bool    = False
        self._color_picker_active: bool = False

        # ── Configure root grid ────────────────────────────────────────
        self.rowconfigure(0, weight=0)   # slot tabs (above content row)
        self.rowconfigure(1, weight=1)   # main content
        self.rowconfigure(2, weight=0)   # status panel
        self.rowconfigure(3, weight=0)   # batch panel (hidden initially)

        self.columnconfigure(0, weight=0, minsize=LEFT_TOOLBAR_WIDTH)
        self.columnconfigure(1, weight=1)
        self.columnconfigure(2, weight=0, minsize=RIGHT_PANEL_WIDTH)

        # Widget references
        self.menu_bar      = None
        self.left_toolbar  = None
        self.slot_tabs     = None
        self.image_viewer  = None
        self.layout_mgr    = None
        self.right_panel   = None
        self.status_panel  = None
        self.batch_panel   = None

        # ── Build & wire ───────────────────────────────────────────────
        self._build_ui()
        # Background task queue (must come after _build_ui so image_viewer exists)
        self._task_queue = TaskQueue(self)
        self._bind_keyboard_shortcuts()
        self._load_session_state()

        # Persist window size on close
        self.protocol("WM_DELETE_WINDOW", self._on_quit)

    # ====================================================================
    # UI construction
    # ====================================================================

    def _build_ui(self) -> None:
        from src.ui.menu_bar     import MenuBar
        from src.ui.left_toolbar import LeftToolbar
        from src.ui.image_viewer import ImageViewer
        from src.ui.right_panel  import RightPanel
        from src.ui.status_panel import StatusPanel
        from src.ui.slot_tabs    import SlotTabs
        from src.ui.layout_manager import LayoutManager
        from src.ui.batch_panel  import BatchPanel

        callbacks = self._make_callbacks()
        cp = self._current_palette

        # Menu bar
        self.menu_bar = MenuBar(self, callbacks)
        self.config(menu=self.menu_bar)

        # Left toolbar (col 0, rows 0-1)
        self.left_toolbar = LeftToolbar(self, callbacks, color_palette=cp)
        self.left_toolbar.grid(
            row=0, column=0, rowspan=2, sticky="ns", padx=(2, 0), pady=2
        )

        # SlotTabs (row 0, col 1)
        self.slot_tabs = SlotTabs(self, callbacks, color_palette=cp)
        self.slot_tabs.grid(row=0, column=1, sticky="ew", padx=2, pady=(2, 0))

        # ImageViewer for SINGLE mode (row 1, col 1)
        self.image_viewer = ImageViewer(
            self,
            on_crop_selected=self._on_crop_selected,
            on_pixel_hover=self._on_pixel_hover_cb,
        )
        self.image_viewer.grid(
            row=1, column=1, sticky="nsew", padx=2, pady=2
        )

        # LayoutManager for grid/compare modes (row 1, col 1) — hidden initially
        self.layout_mgr = LayoutManager(self, callbacks, color_palette=cp)

        # Right panel (col 2, rows 0-1) — hidden by default
        self.right_panel = RightPanel(
            self,
            on_annotation_save=self._on_annotation_autosave,
            on_label_change=self._on_label_change,
            classes=self._classifier.list_classes(),
            color_palette=cp,
        )

        # Status panel (row 2, full width)
        self.status_panel = StatusPanel(self, color_palette=cp)
        self.status_panel.grid(
            row=2, column=0, columnspan=3, sticky="ew"
        )

        # Batch panel (row 3, full width) — hidden by default
        self.batch_panel = BatchPanel(
            self, self._slot_manager, callbacks, color_palette=cp
        )

        # Refresh recent-files menu
        self.menu_bar.update_recent_files(self._config.get_recent_files())

    # ====================================================================
    # Callbacks dict
    # ====================================================================

    def _make_callbacks(self) -> dict:
        return {
            # File
            "open_image":            self._on_open_image,
            "open_folder":           self._on_open_folder,
            "open_new_slot":         self._on_open_new_slot,
            "open_recent":           self._on_open_recent,
            "paste_clipboard":       self._on_paste_clipboard,
            "save":                  self._on_save,
            "save_as":               self._on_save_as,
            "save_all":              self._on_save_all,
            "export_annotations":    self._on_export_annotations,
            "export_gallery":        self._on_export_gallery,
            "export_html_report":    self._on_export_html_report,
            "batch_rename":          self._on_batch_rename,
            "quit":                  self._on_quit,
            # Edit
            "undo":                  self._on_undo,
            "redo":                  self._on_redo,
            "delete_from_session":   self._on_delete_from_session,
            "reset_image":           self._on_reset_image,
            "copy_annotation_from_prev": self._on_copy_annotation_from_prev,
            "split_image":           self._on_split_image,
            # Filters (basic)
            "grayscale":             lambda: self._apply_filter(ip.apply_grayscale),
            "blur":                  lambda: self._apply_filter(ip.apply_blur),
            "sharpen":               lambda: self._apply_filter(ip.apply_sharpen),
            "contrast":              lambda: self._apply_filter(ip.apply_contrast),
            "brightness":            lambda: self._apply_filter(ip.apply_brightness),
            "invert":                lambda: self._apply_filter(ip.apply_invert),
            "autocontrast":          lambda: self._apply_filter(ip.apply_autocontrast),
            # Filters (new v2.0)
            "equalize":              lambda: self._apply_filter(ip.apply_equalize),
            "denoise":               lambda: self._apply_filter(ip.apply_denoise),
            "edge_detect":           lambda: self._apply_filter(ip.apply_edge_detect),
            "emboss":                lambda: self._apply_filter(ip.apply_emboss),
            "posterize":             lambda: self._apply_filter(ip.apply_posterize),
            "solarize":              lambda: self._apply_filter(ip.apply_solarize),
            # Segmentation
            "threshold":             lambda: self._apply_filter(ip.apply_threshold),
            "binary_mask":           lambda: self._apply_filter(ip.apply_binary_mask),
            "extract_roi":           self._on_extract_roi,
            # 3-D Visualisation
            "simulated_map":         lambda: self._apply_filter(ip.simulate_depth_map),
            "intensity_surface":     lambda: self._apply_filter(ip.simulate_3d_surface),
            "slice_stack":           lambda: self._apply_filter(ip.simulate_slice_stack),
            # Toolbar tools
            "zoom_in":               self._on_zoom_in,
            "zoom_out":              self._on_zoom_out,
            "original_size":         self._on_original_size,
            "fit":                   self._on_fit,
            "crop_mode":             self._on_toggle_crop_mode,
            "rotate":                self._on_rotate,
            "resize":                self._on_resize,
            "compress":              self._on_compress,
            "pointer_mode":          self._on_pointer_mode,
            "toggle_right_panel":    self.toggle_right_panel,
            "toggle_metadata_panel": self._on_toggle_metadata_panel,
            "toggle_batch_panel":    self.toggle_batch_panel,
            "toggle_color_picker":   self._on_toggle_color_picker,
            # Navigation
            "prev_image":            self._on_prev_image,
            "next_image":            self._on_next_image,
            # Slot management
            "set_active_slot":       self._slot_manager.set_active,
            "close_slot":            self._on_close_slot,
            "close_active_slot":     self._on_close_active_slot,
            "duplicate_slot":        self._on_duplicate_slot,
            "next_slot":             self._on_next_slot,
            "prev_slot":             self._on_prev_slot,
            # Layout modes
            "layout_single":         lambda: self._set_layout(LAYOUT_SINGLE),
            "layout_2x1":            lambda: self._set_layout(LAYOUT_2X1),
            "layout_2x2":            lambda: self._set_layout(LAYOUT_2X2),
            "layout_3x2":            lambda: self._set_layout(LAYOUT_3X2),
            "layout_compare":        lambda: self._set_layout(LAYOUT_COMPARE),
            # Batch after-op refresh
            "refresh_slot_after_batch": self._on_refresh_slot_after_batch,
            # Quick classify 1-9
            **{
                f"quick_class_{i}": (lambda i=i: self._quick_classify(i))
                for i in range(1, 10)
            },
            # Misc
            "show_about":            self._show_about,
            "show_log_viewer":       self._show_log_viewer,
            "toggle_theme":          self._on_toggle_theme,
            # Tools — Export
            "export_coco":           lambda: self._on_export_format("coco"),
            "export_yolo":           lambda: self._on_export_format("yolo"),
            "export_pascal_voc":     lambda: self._on_export_format("pascal_voc"),
            "export_csv":            lambda: self._on_export_format("csv"),
            "export_huggingface":    lambda: self._on_export_format("huggingface"),
            "export_tfrecord":       lambda: self._on_export_format("tfrecord"),
            # Tools — Panels
            "show_review_queue":     self._show_review_queue,
            "show_dataset_health":   self._show_dataset_health,
            # Tools — Pipeline Studio
            "show_pipeline_studio":  self._show_pipeline_studio,
            "show_pipeline_run":     self._show_pipeline_run,
            # Tools — Review Studio
            "show_review_studio":    self._show_review_studio,
        }

    # ====================================================================
    # Keyboard shortcuts
    # ====================================================================

    def _bind_keyboard_shortcuts(self) -> None:
        b = self.bind_all
        b("<Control-o>",         lambda e: self._on_open_image())
        b("<Control-O>",         lambda e: self._on_open_image())
        b("<Control-Shift-O>",   lambda e: self._on_open_folder())
        b("<Control-n>",         lambda e: self._on_open_new_slot())
        b("<Control-N>",         lambda e: self._on_open_new_slot())
        b("<Control-s>",         lambda e: self._on_save())
        b("<Control-S>",         lambda e: self._on_save())
        b("<Control-Shift-S>",   lambda e: self._on_save_as())
        b("<Control-z>",         lambda e: self._on_undo())
        b("<Control-y>",         lambda e: self._on_redo())
        b("<Control-w>",         lambda e: self._on_close_active_slot())
        b("<Control-W>",         lambda e: self._on_close_active_slot())
        b("<Control-Tab>",       lambda e: self._on_next_slot())
        b("<Control-Shift-Tab>", lambda e: self._on_prev_slot())
        b("<Control-v>",         lambda e: self._on_paste_clipboard())
        b("<Control-V>",         lambda e: self._on_paste_clipboard())
        b("<Left>",              lambda e: self._on_prev_image())
        b("<Right>",             lambda e: self._on_next_image())
        b("<plus>",              lambda e: self._on_zoom_in())
        b("<KP_Add>",            lambda e: self._on_zoom_in())
        b("<minus>",             lambda e: self._on_zoom_out())
        b("<KP_Subtract>",       lambda e: self._on_zoom_out())
        b("<f>",                 lambda e: self._on_fit())
        b("<F>",                 lambda e: self._on_fit())
        b("<0>",                 lambda e: self._on_original_size())
        b("<KP_0>",              lambda e: self._on_original_size())
        b("<Delete>",            lambda e: self._on_delete_from_session())
        b("<Escape>",            lambda e: self._on_escape())
        # Quick classify 1-9
        for i in range(1, 10):
            b(f"<{i}>", lambda e, n=i: self._quick_classify(n))

    # ====================================================================
    # Slot management
    # ====================================================================

    def _on_slot_change(self) -> None:
        """Called by SlotManager whenever any slot state changes."""
        self._refresh_all_ui()

    def _refresh_all_ui(self) -> None:
        """Sync every UI widget with current SlotManager state."""
        slot = self._slot_manager.get_active()

        # Update slot tabs
        if self.slot_tabs:
            self.slot_tabs.refresh(
                self._slot_manager.all_slots(),
                self._slot_manager.active_slot_id,
                color_palette=self._current_palette,
            )

        # Update viewer / layout manager
        if self._layout_mode == LAYOUT_SINGLE:
            if slot and slot.pil_image:
                self.image_viewer.load_image(slot.pil_image)
            else:
                self.image_viewer.clear()
        else:
            self.layout_mgr.refresh(
                self._slot_manager.all_slots(),
                self._slot_manager.active_slot_id,
            )

        # Update batch panel slot list
        if self.batch_panel:
            self.batch_panel.refresh(
                self._slot_manager.all_slots(),
                color_palette=self._current_palette,
            )

        # Update right panel metadata
        if slot and self.right_panel:
            self.right_panel.set_current_image(slot.path)
            # Populate annotation fields from stored annotation
            ann = self._annotator.get_annotation(
                os.path.basename(slot.path)
            ) if slot.path else {}
            if ann:
                self.right_panel.load_annotation(ann)
            # Build metadata dict from PIL
            if slot.pil_image:
                meta = self._build_metadata_dict(slot.pil_image, slot.path)
                self.right_panel.load_metadata(meta)

        # Update status bar
        if slot and slot.pil_image:
            stats = self._stats_mgr.compute_image_stats(
                slot.pil_image,
                slot.path,
            )
            stats["class_name"] = (
                self._classifier.get_class(os.path.basename(slot.path))
            )
            ann = self._annotator.get_annotation(os.path.basename(slot.path)) or {}
            stats["note"] = ann.get("note", "")
            if self.status_panel:
                self.status_panel.update(stats)
            # Session counter
            paths = slot.session_paths
            if paths and self.status_panel:
                self.status_panel.update_session_counter(
                    slot.session_index + 1, len(paths)
                )
        elif self.status_panel:
            self.status_panel.clear()

        # Window title
        if slot and slot.path:
            title = os.path.basename(slot.path)
            if slot.is_modified:
                title = "● " + title
            self.title(f"{APP_TITLE}  v{VERSION} — {title}")
        else:
            self.title(f"{APP_TITLE}  v{VERSION}")

    # ====================================================================
    # File handlers
    # ====================================================================

    def _on_open_image(self) -> None:
        """Open an image file into the active (or a new) slot (async load)."""
        path = self._file_manager.ask_open_path()
        if not path:
            return
        self._load_path_async(path, force_new=False)

    def _on_open_new_slot(self) -> None:
        """Force-open an image in a brand new slot (async load)."""
        if not self._slot_manager.has_free_slot():
            messagebox.showwarning(
                "Slots pleins",
                f"Nombre maximum de slots atteint ({self._slot_manager.MAX_SLOTS}).",
            )
            return
        path = self._file_manager.ask_open_path()
        if not path:
            return
        self._load_path_async(path, force_new=True)

    def _load_path_async(self, path: str, force_new: bool = False) -> None:
        """Show spinner, load *path* via TaskQueue, then finish on main thread."""
        self.image_viewer.show_spinner()
        self.title(f"{APP_TITLE} — Chargement : {os.path.basename(path)}…")

        def _worker(**_kw) -> Optional[Image.Image]:
            return self._file_manager.load_path(path)

        task = Task(
            name=f"Ouvrir {os.path.basename(path)}",
            fn=_worker,
            priority=PRIORITY_HIGH,
            on_complete=lambda img: self._finish_async_open(img, path, force_new),
            on_error=lambda exc: self._finish_async_open(None, path, force_new),
        )
        self._task_queue.submit(task)

    def _finish_async_open(
        self,
        img: Optional[Image.Image],
        path: str,
        force_new: bool,
    ) -> None:
        """Called on the main thread once the background load finishes."""
        self.image_viewer.hide_spinner()
        if img is None:
            messagebox.showerror("Erreur de lecture", f"Impossible d'ouvrir l'image :\n{path}")
            self._refresh_all_ui()
            return
        if not self._check_memory(img):
            self._refresh_all_ui()
            return
        self._config.add_recent_file(path)
        self._config.set_last_directory(os.path.dirname(path))
        self._open_image_in_slot(img, path, force_new=force_new)
        self.menu_bar.update_recent_files(self._config.get_recent_files())

    def _on_open_folder(self) -> None:
        """Open all images in a folder into the current (or new) slot."""
        initial_dir = self._config.get_last_directory()
        paths = self._file_manager.open_folder()
        if not paths:
            return
        self._config.set_last_directory(os.path.dirname(paths[0]))
        # Load first image
        img = self._loader.load_image(paths[0])
        if img is None:
            messagebox.showerror("Erreur", f"Impossible d'ouvrir :\n{paths[0]}")
            return
        self._loader.load_session(paths)
        slot_id = self._slot_manager.open_folder_in_slot(paths, img)
        self._loader.go_to(0)
        # Auto-switch to single view so the first image shows immediately
        if self._layout_mode != LAYOUT_SINGLE:
            self._set_layout(LAYOUT_SINGLE)

    def _on_open_recent(self, path: str) -> None:
        """Open a recently used file (async load)."""
        if not os.path.isfile(path):
            messagebox.showwarning("Fichier introuvable", f"Introuvable :\n{path}")
            return
        self._load_path_async(path, force_new=False)

    def _on_paste_clipboard(self) -> None:
        """Open an image pasted from the clipboard (Ctrl+V)."""
        try:
            from PIL import ImageGrab
            from src.utils.validators import is_valid_image as _is_valid
            content = ImageGrab.grabclipboard()
            if content is None:
                messagebox.showinfo(
                    "Presse-papiers",
                    "Aucune image dans le presse-papiers.",
                )
                return
            # File-list drop (e.g. Windows Explorer copy)
            if isinstance(content, list):
                for f in content:
                    if isinstance(f, str) and _is_valid(f):
                        img = self._loader.load_image(f)
                        if img:
                            if not self._check_memory(img):
                                return
                            self._config.add_recent_file(f)
                            self._config.set_last_directory(os.path.dirname(f))
                            self._open_image_in_slot(img, f)
                            self.menu_bar.update_recent_files(
                                self._config.get_recent_files()
                            )
                        return
                return
            if isinstance(content, Image.Image):
                if not self._check_memory(content):
                    return
                self._open_image_in_slot(content, "")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Presse-papiers", f"Impossible de coller l'image :\n{exc}")

    def _check_memory(self, img: Image.Image) -> bool:
        """Warn the user if *img* would use more than MEMORY_GUARD_MB in RAM.

        Returns False if the user declines to continue.
        """
        iw, ih = img.size
        bands = len(img.getbands())
        mb = iw * ih * bands / (1024 * 1024)
        if mb > MEMORY_GUARD_MB:
            return messagebox.askyesno(
                "Image très grande",
                f"Cette image est très grande (~{mb:.0f} Mo décompressée).\n"
                "Continuer l'ouverture peut consommer beaucoup de mémoire.\n\n"
                "Continuer quand même ?",
            )
        return True

    def _open_image_in_slot(
        self,
        img: Image.Image,
        path: str,
        force_new: bool = False,
    ) -> None:
        """Place *img* in the active slot (or a new slot if forced/none open)."""
        active = self._slot_manager.get_active()
        if force_new or active is None:
            self._slot_manager.open_in_slot(path, img)
        else:
            self._slot_manager.push_state(active.slot_id, active.pil_image)
            self._slot_manager.set_image(active.slot_id, img)
            active.path            = path
            active.original_image  = img.copy()
            active.is_modified     = False
            active.session_paths   = [path]
            active.session_index   = 0
        self._loader.load_session([path])
        if self._layout_mode != LAYOUT_SINGLE:
            self._set_layout(LAYOUT_SINGLE)

    def _on_save(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None or slot.pil_image is None:
            messagebox.showwarning("Enregistrer", "Aucune image à enregistrer.")
            return
        if not slot.path:
            self._on_save_as()
            return
        ok = self._file_manager.save_image(slot.pil_image, slot.path)
        if ok:
            self._slot_manager.mark_saved(slot.slot_id)
            self._refresh_all_ui()
            messagebox.showinfo("Enregistré", f"Image sauvegardée :\n{slot.path}")

    def _on_save_as(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None or slot.pil_image is None:
            messagebox.showwarning("Enregistrer sous", "Aucune image à enregistrer.")
            return
        ok, path = self._file_manager.save_as_image(slot.pil_image)
        if ok and path:
            slot.path = path
            self._slot_manager.mark_saved(slot.slot_id)
            self._config.add_recent_file(path)
            self._refresh_all_ui()
            messagebox.showinfo("Enregistré", f"Image sauvegardée :\n{path}")

    def _on_save_all(self) -> None:
        """Save every modified slot."""
        saved = 0
        for slot in self._slot_manager.all_slots():
            if slot.is_modified and slot.path and slot.pil_image:
                ok = self._file_manager.save_image(slot.pil_image, slot.path)
                if ok:
                    self._slot_manager.mark_saved(slot.slot_id)
                    saved += 1
        if saved:
            self._refresh_all_ui()
            messagebox.showinfo("Enregistrer tout",
                                f"{saved} image(s) sauvegardée(s).")
        else:
            messagebox.showinfo("Enregistrer tout",
                                "Aucune modification à sauvegarder.")

    def _on_export_annotations(self) -> None:
        path_json = filedialog.asksaveasfilename(
            title="Exporter les annotations (JSON)",
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("CSV", "*.csv"), ("Tous", "*.*")],
        )
        if not path_json:
            return
        if path_json.lower().endswith(".csv"):
            ann_data = [
                {"filename": k, **v}
                for k, v in self._annotator.all_annotations().items()
            ]
            ok = self._file_manager.export_csv(ann_data, path_json)
        else:
            ok = self._annotator.export_json(path_json)
        if ok:
            messagebox.showinfo("Export", f"Annotations exportées :\n{path_json}")

    def _on_export_gallery(self) -> None:
        """Export all open slot images as a contact sheet PNG."""
        images = [
            (s.pil_image, os.path.basename(s.path) if s.path else f"slot_{s.slot_id}")
            for s in self._slot_manager.all_slots()
            if s.pil_image is not None
        ]
        if not images:
            messagebox.showwarning("Planche contact",
                                   "Aucune image ouverte.")
            return

        # ── Settings dialog ───────────────────────────────────────────
        dlg = tk.Toplevel(self)
        dlg.title("Paramètres de la planche contact")
        dlg.resizable(False, False)
        dlg.grab_set()
        cp = self._current_palette
        dlg.configure(bg=cp["bg_panel"])

        def _lbl(text: str, row: int) -> None:
            tk.Label(dlg, text=text, bg=cp["bg_panel"],
                     fg=cp["text_secondary"], font=("Segoe UI", 9),
                     anchor="w").grid(row=row, column=0, sticky="w",
                                      padx=12, pady=4)

        _lbl("Colonnes :", 0)
        cols_var = tk.IntVar(value=4)
        tk.Spinbox(dlg, from_=1, to=10, textvariable=cols_var,
                   width=5, font=("Segoe UI", 9)).grid(
            row=0, column=1, padx=12, pady=4, sticky="w")

        _lbl("Largeur miniature (px) :", 1)
        tw_var = tk.IntVar(value=200)
        tk.Spinbox(dlg, from_=50, to=800, textvariable=tw_var,
                   width=6, font=("Segoe UI", 9)).grid(
            row=1, column=1, padx=12, pady=4, sticky="w")

        _lbl("Hauteur miniature (px) :", 2)
        th_var = tk.IntVar(value=150)
        tk.Spinbox(dlg, from_=50, to=600, textvariable=th_var,
                   width=6, font=("Segoe UI", 9)).grid(
            row=2, column=1, padx=12, pady=4, sticky="w")

        _lbl("Fond (HEX) :", 3)
        bg_var = tk.StringVar(value="#ffffff")
        tk.Entry(dlg, textvariable=bg_var, width=8,
                 font=("Segoe UI", 9)).grid(
            row=3, column=1, padx=12, pady=4, sticky="w")

        result: dict = {}

        def _ok() -> None:
            result["cols"]     = max(1, cols_var.get())
            result["tw"]       = max(50, tw_var.get())
            result["th"]       = max(50, th_var.get())
            result["bg"]       = bg_var.get().strip() or "#ffffff"
            dlg.destroy()

        def _cancel() -> None:
            dlg.destroy()

        btn_row = tk.Frame(dlg, bg=cp["bg_panel"])
        btn_row.grid(row=4, column=0, columnspan=2, pady=8)
        tk.Button(btn_row, text="OK", bg=cp["accent"], fg="white",
                  relief="flat", font=("Segoe UI", 9), cursor="hand2",
                  command=_ok, padx=16).pack(side="left", padx=6)
        tk.Button(btn_row, text="Annuler", bg=cp["bg_light"],
                  fg=cp["text_primary"], relief="flat",
                  font=("Segoe UI", 9), cursor="hand2",
                  command=_cancel, padx=10).pack(side="left", padx=6)

        from src.utils.helpers import center_window
        center_window(dlg, self)
        self.wait_window(dlg)

        if not result:   # user cancelled
            return

        # parse bg hex
        try:
            bg_hex = result["bg"]
            bg_rgb = tuple(int(bg_hex.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
        except Exception:
            bg_rgb = (255, 255, 255)

        path = filedialog.asksaveasfilename(
            title="Exporter la planche contact",
            defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg")],
        )
        if not path:
            return
        try:
            sheet = ip.make_contact_sheet(
                images,
                cols=result["cols"],
                thumb_size=(result["tw"], result["th"]),
                bg_color=bg_rgb,
            )
            sheet.save(path)
            messagebox.showinfo("Planche contact",
                                f"Planche contact sauvegardée :\n{path}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Erreur", str(exc))

    def _on_export_html_report(self) -> None:
        """Generate a simple HTML report of the current session."""
        slots = self._slot_manager.all_slots()
        if not slots:
            messagebox.showwarning("Rapport HTML",
                                   "Aucun slot ouvert.")
            return
        path = filedialog.asksaveasfilename(
            title="Exporter le rapport HTML",
            defaultextension=".html",
            filetypes=[("HTML", "*.html")],
        )
        if not path:
            return
        lines = [
            "<!DOCTYPE html>",
            "<html><head><meta charset='utf-8'>",
            f"<title>TkImage Studio — Rapport</title>",
            "<style>body{font-family:sans-serif;background:#111;color:#ccc}"
            "table{border-collapse:collapse;width:100%}"
            "td,th{border:1px solid #444;padding:6px}th{background:#222}"
            "</style></head><body>",
            f"<h1>TkImage Studio v{VERSION} — Rapport de session</h1>",
            "<table><tr><th>#</th><th>Fichier</th><th>Dimensions</th>"
            "<th>Mode</th><th>Classe</th><th>Note</th><th>Tags</th></tr>",
        ]
        for s in slots:
            ann = self._annotator.get_annotation(
                os.path.basename(s.path)
            ) or {}
            w, h = (s.pil_image.size if s.pil_image else ("?", "?"))
            mode  = s.pil_image.mode if s.pil_image else "?"
            cls   = s.class_label or "—"
            note  = ann.get("note", "—")
            tags  = ", ".join(ann.get("tags", []))
            fname = os.path.basename(s.path) or f"Slot {s.slot_id}"
            lines.append(
                f"<tr><td>{s.slot_id}</td><td>{fname}</td>"
                f"<td>{w}×{h}</td><td>{mode}</td><td>{cls}</td>"
                f"<td>{note}</td><td>{tags}</td></tr>"
            )
        lines += ["</table></body></html>"]
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines))
            messagebox.showinfo("Rapport HTML",
                                f"Rapport exporté :\n{path}")
        except OSError as exc:
            messagebox.showerror("Erreur", str(exc))

    def _on_batch_rename(self) -> None:
        """Simple batch rename with a prefix + sequential number."""
        slots = self._slot_manager.all_slots()
        if not slots:
            messagebox.showwarning("Renommage", "Aucun slot ouvert.")
            return
        prefix = simpledialog.askstring(
            "Renommage par lot",
            "Préfixe pour les fichiers renommés :",
            initialvalue="image_",
        )
        if not prefix:
            return
        renamed = 0
        for i, slot in enumerate(slots, start=1):
            if not slot.path:
                continue
            ext      = os.path.splitext(slot.path)[1].lower()
            new_name = f"{prefix}{i:04d}{ext}"
            new_path = os.path.join(os.path.dirname(slot.path), new_name)
            try:
                os.rename(slot.path, new_path)
                slot.path = new_path
                renamed += 1
            except OSError as exc:
                logger.warning("Rename failed: %s", exc)
        if renamed:
            self._refresh_all_ui()
            messagebox.showinfo("Renommage", f"{renamed} fichier(s) renommé(s).")

    # ====================================================================
    # Edit handlers
    # ====================================================================

    def _on_undo(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None:
            return
        img = self._slot_manager.undo(slot.slot_id)
        if img is None:
            messagebox.showinfo("Annuler", "Rien à annuler.")
            return
        self._refresh_all_ui()

    def _on_redo(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None:
            return
        img = self._slot_manager.redo(slot.slot_id)
        if img is None:
            messagebox.showinfo("Rétablir", "Rien à rétablir.")
            return
        self._refresh_all_ui()

    def _on_delete_from_session(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None:
            return
        paths = slot.session_paths
        if not paths:
            return
        idx = slot.session_index
        paths.pop(idx)
        if not paths:
            self._slot_manager.close_slot(slot.slot_id)
            return
        slot.session_index = min(idx, len(paths) - 1)
        new_path = paths[slot.session_index]
        slot.path = new_path
        img = self._loader.load_image(new_path)
        if img:
            self._slot_manager.set_image(slot.slot_id, img)
        self._refresh_all_ui()

    def _on_reset_image(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None or slot.original_image is None:
            messagebox.showwarning("Réinitialiser", "Aucune image originale disponible.")
            return
        self._slot_manager.push_state(slot.slot_id, slot.pil_image)
        self._slot_manager.set_image(slot.slot_id, slot.original_image)
        self._slot_manager.mark_modified(slot.slot_id)
        self._refresh_all_ui()

    def _on_copy_annotation_from_prev(self) -> None:
        """Copy annotation from the previous image to the current one."""
        slot = self._slot_manager.get_active()
        if slot is None or not slot.path:
            return
        idx = slot.session_index
        if idx <= 0:
            messagebox.showinfo("Copier annotation", "Aucune image précédente.")
            return
        prev_path = slot.session_paths[idx - 1]
        prev_fname = os.path.basename(prev_path)
        curr_fname = os.path.basename(slot.path)
        ann = self._annotator.get_annotation(prev_fname)
        if ann:
            self._annotator.set_annotation(curr_fname, ann)
            if self.right_panel:
                self.right_panel.load_annotation(ann)
            messagebox.showinfo(
                "Copier annotation",
                f"Annotation copiée de :\n{prev_fname}",
            )

    def _on_split_image(self) -> None:
        """Split the active image into a grid of tiles (with preview dialog)."""
        slot = self._slot_manager.get_active()
        if slot is None or slot.pil_image is None:
            messagebox.showwarning("Découper", "Aucune image active.")
            return

        # ── Splitter dialog ───────────────────────────────────────────
        dlg = tk.Toplevel(self)
        dlg.title("Découper en tuiles")
        dlg.resizable(False, False)
        dlg.grab_set()
        cp = self._current_palette
        dlg.configure(bg=cp["bg_panel"])

        ctrl = tk.Frame(dlg, bg=cp["bg_panel"])
        ctrl.pack(side="left", fill="y", padx=12, pady=12)

        def _lbl(text: str) -> None:
            tk.Label(ctrl, text=text, bg=cp["bg_panel"],
                     fg=cp["text_secondary"], font=("Segoe UI", 9),
                     anchor="w").pack(fill="x")

        _lbl("Colonnes :")
        cols_var = tk.IntVar(value=2)
        tk.Spinbox(ctrl, from_=1, to=20, textvariable=cols_var,
                   width=5, font=("Segoe UI", 9)).pack(fill="x", pady=(0, 8))

        _lbl("Lignes :")
        rows_var = tk.IntVar(value=2)
        tk.Spinbox(ctrl, from_=1, to=20, textvariable=rows_var,
                   width=5, font=("Segoe UI", 9)).pack(fill="x", pady=(0, 8))

        # Preview canvas
        PREV_W, PREV_H = 320, 240
        prev_frame = tk.Frame(dlg, bg=cp["bg_panel"])
        prev_frame.pack(side="left", fill="both", expand=True, padx=12, pady=12)

        tk.Label(prev_frame, text="Aperçu de la grille",
                 bg=cp["bg_panel"], fg=cp["text_secondary"],
                 font=("Segoe UI", 9)).pack()

        prev_canvas = tk.Canvas(prev_frame, width=PREV_W, height=PREV_H,
                                bg=cp["canvas_bg"], highlightthickness=1,
                                highlightbackground=cp["border"])
        prev_canvas.pack()

        _preview_tk: list = [None]   # mutable container for PhotoImage ref

        def _refresh_preview(*_) -> None:
            c = max(1, cols_var.get())
            r = max(1, rows_var.get())
            iw, ih = slot.pil_image.size
            thumb = slot.pil_image.copy()
            scale = min(PREV_W / iw, PREV_H / ih)
            tw = max(1, int(iw * scale))
            th = max(1, int(ih * scale))
            thumb = thumb.resize((tw, th), Image.LANCZOS)
            from PIL import ImageDraw
            draw = ImageDraw.Draw(thumb)
            cw = tw // c
            ch_ = th // r
            for ci in range(1, c):
                draw.line([(ci * cw, 0), (ci * cw, th)], fill="#ff5555", width=1)
            for ri in range(1, r):
                draw.line([(0, ri * ch_), (tw, ri * ch_)], fill="#ff5555", width=1)
            from PIL import ImageTk as _ITk
            _preview_tk[0] = _ITk.PhotoImage(thumb)
            prev_canvas.delete("all")
            ox = (PREV_W - tw) // 2
            oy = (PREV_H - th) // 2
            prev_canvas.create_image(ox, oy, anchor="nw",
                                     image=_preview_tk[0])

        cols_var.trace_add("write", _refresh_preview)
        rows_var.trace_add("write", _refresh_preview)
        _refresh_preview()

        result: dict = {}

        def _ok() -> None:
            result["cols"] = max(1, cols_var.get())
            result["rows"] = max(1, rows_var.get())
            dlg.destroy()

        def _cancel() -> None:
            dlg.destroy()

        btn_row = tk.Frame(dlg, bg=cp["bg_panel"])
        btn_row.pack(side="bottom", fill="x", padx=12, pady=8)
        tk.Button(btn_row, text="Découper et enregistrer",
                  bg=cp["accent"], fg="white", relief="flat",
                  font=("Segoe UI", 9), cursor="hand2",
                  command=_ok, padx=12).pack(side="left", padx=6)
        tk.Button(btn_row, text="Annuler", bg=cp["bg_light"],
                  fg=cp["text_primary"], relief="flat",
                  font=("Segoe UI", 9), cursor="hand2",
                  command=_cancel, padx=10).pack(side="left", padx=6)

        from src.utils.helpers import center_window
        center_window(dlg, self)
        self.wait_window(dlg)

        if not result:
            return

        out_dir = filedialog.askdirectory(title="Dossier de sortie des tuiles")
        if not out_dir:
            return

        cols = result["cols"]
        rows = result["rows"]
        tiles = ip.split_image_tiles(slot.pil_image, cols, rows)
        base = os.path.splitext(os.path.basename(slot.path))[0] or "tile"
        saved = 0
        for tile_img, c, r in tiles:
            out_path = os.path.join(out_dir, f"{base}_tile_r{r:02d}_c{c:02d}.png")
            try:
                tile_img.save(out_path)
                saved += 1
            except OSError:
                pass
        messagebox.showinfo("Découper", f"{saved} tuile(s) sauvegardée(s) dans :\n{out_dir}")

    # ====================================================================
    # Filter handlers
    # ====================================================================

    def _apply_filter(self, filter_fn) -> None:
        slot = self._slot_manager.get_active()
        if slot is None or slot.pil_image is None:
            messagebox.showwarning("Filtre", "Ouvrez d'abord une image.")
            return
        self._slot_manager.push_state(slot.slot_id, slot.pil_image)
        try:
            result = filter_fn(slot.pil_image)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Erreur de filtre", str(exc))
            self._slot_manager.undo(slot.slot_id)   # roll back
            return
        self._slot_manager.set_image(slot.slot_id, result)
        self._slot_manager.mark_modified(slot.slot_id)
        self._refresh_all_ui()

    def _on_extract_roi(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None or slot.pil_image is None:
            return
        if self.image_viewer is None:
            return
        box = self.image_viewer.get_current_box()
        if box is None:
            messagebox.showinfo(
                "Extraire ROI",
                "Tracez un rectangle en mode recadrage (✂) puis réessayez.",
            )
            return
        self._slot_manager.push_state(slot.slot_id, slot.pil_image)
        result = slot.pil_image.crop(box)
        self._slot_manager.set_image(slot.slot_id, result)
        self._slot_manager.mark_modified(slot.slot_id)
        self._refresh_all_ui()

    # ====================================================================
    # Toolbar / view tools
    # ====================================================================

    def _on_zoom_in(self) -> None:
        if self.image_viewer:
            self.image_viewer.zoom_in()

    def _on_zoom_out(self) -> None:
        if self.image_viewer:
            self.image_viewer.zoom_out()

    def _on_original_size(self) -> None:
        if self.image_viewer:
            self.image_viewer.zoom_original()

    def _on_fit(self) -> None:
        if self.image_viewer:
            self.image_viewer.fit_to_window()

    def _on_toggle_crop_mode(self) -> None:
        self._crop_mode_active = not self._crop_mode_active
        if self.image_viewer:
            self.image_viewer.enable_crop_mode(self._crop_mode_active)
        if self.left_toolbar:
            self.left_toolbar.set_tool_active("crop_mode", self._crop_mode_active)

    def _on_toggle_color_picker(self) -> None:
        self._color_picker_active = not self._color_picker_active
        if self.image_viewer:
            if self._color_picker_active:
                self.image_viewer.enable_color_pick_mode()
            else:
                self.image_viewer.enable_crop_mode(False)
        if self.left_toolbar:
            self.left_toolbar.set_tool_active(
                "toggle_color_picker", self._color_picker_active
            )

    def _on_rotate(self) -> None:
        self._apply_filter(lambda img: img.rotate(90, expand=True))

    def _on_resize(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None or slot.pil_image is None:
            return
        w, h = slot.pil_image.size
        new_w = simpledialog.askinteger(
            "Redimensionner", f"Nouvelle largeur (actuelle : {w}) :",
            initialvalue=w, minvalue=1
        )
        if not new_w:
            return
        new_h = simpledialog.askinteger(
            "Redimensionner", f"Nouvelle hauteur (actuelle : {h}) :",
            initialvalue=h, minvalue=1
        )
        if not new_h:
            return
        self._apply_filter(lambda img: ip.resize_image(img, new_w, new_h))

    def _on_compress(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None or slot.pil_image is None or not slot.path:
            messagebox.showwarning("Compresser",
                                   "Ouvrez d'abord une image avec un chemin.")
            return
        quality = simpledialog.askinteger(
            "Compression JPEG", "Qualité JPEG (1-95) :",
            initialvalue=75, minvalue=1, maxvalue=95
        )
        if not quality:
            return
        path = filedialog.asksaveasfilename(
            title="Enregistrer l'image compressée",
            defaultextension=".jpg",
            filetypes=[("JPEG", "*.jpg *.jpeg")],
        )
        if not path:
            return
        try:
            slot.pil_image.convert("RGB").save(path, "JPEG", quality=quality)
            messagebox.showinfo("Compressé", f"Image compressée :\n{path}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Erreur", str(exc))

    def _on_pointer_mode(self) -> None:
        self._crop_mode_active = False
        self._color_picker_active = False
        if self.image_viewer:
            self.image_viewer.enable_crop_mode(False)
        if self.left_toolbar:
            self.left_toolbar.set_tool_active("crop_mode", False)
            self.left_toolbar.set_tool_active("toggle_color_picker", False)

    def _on_escape(self) -> None:
        self._on_pointer_mode()

    def _on_crop_selected(self, box: tuple[int, int, int, int]) -> None:
        """Called by ImageViewer when a crop rectangle is confirmed."""
        pass  # Crop is applied via extract_roi callback

    def _on_pixel_hover_cb(self, ix: int, iy: int, pixel: tuple) -> None:
        """Called by ImageViewer on mouse-move; forwards pixel info to status bar."""
        if self.status_panel:
            self.status_panel.update_pixel(ix, iy, pixel)


    # ====================================================================
    # Navigation (within slot session)
    # ====================================================================

    def _on_prev_image(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None:
            return
        new_path = self._slot_manager.slot_prev(slot.slot_id)
        if new_path:
            img = self._loader.load_image(new_path)
            if img:
                self._slot_manager.set_image(slot.slot_id, img)
                slot.is_modified = False
                self._refresh_all_ui()

    def _on_next_image(self) -> None:
        slot = self._slot_manager.get_active()
        if slot is None:
            return
        new_path = self._slot_manager.slot_next(slot.slot_id)
        if new_path:
            img = self._loader.load_image(new_path)
            if img:
                self._slot_manager.set_image(slot.slot_id, img)
                slot.is_modified = False
                self._refresh_all_ui()

    # ====================================================================
    # Slot operations
    # ====================================================================

    def _on_close_slot(self, slot_id: int) -> None:
        slot = self._slot_manager.get_slot(slot_id)
        if slot and slot.is_modified:
            ans = messagebox.askyesnocancel(
                "Fermer le slot",
                f"Le slot {slot_id} a des modifications non sauvegardées.\n"
                "Enregistrer avant de fermer ?",
            )
            if ans is None:    # Cancel
                return
            if ans:            # Yes → save
                if slot.pil_image and slot.path:
                    self._file_manager.save_image(slot.pil_image, slot.path)
        self._slot_manager.close_slot(slot_id)

    def _on_close_active_slot(self) -> None:
        sid = self._slot_manager.active_slot_id
        if sid != -1:
            self._on_close_slot(sid)

    def _on_duplicate_slot(self, slot_id: int) -> None:
        if not self._slot_manager.has_free_slot():
            messagebox.showwarning("Dupliquer", "Tous les slots sont utilisés.")
            return
        new_id = self._slot_manager.duplicate_slot(slot_id)
        if new_id is None:
            messagebox.showwarning("Dupliquer", "Impossible de dupliquer le slot.")

    def _on_next_slot(self) -> None:
        slots = self._slot_manager.all_slots()
        if len(slots) < 2:
            return
        ids  = [s.slot_id for s in slots]
        curr = self._slot_manager.active_slot_id
        try:
            idx = ids.index(curr)
        except ValueError:
            return
        self._slot_manager.set_active(ids[(idx + 1) % len(ids)])

    def _on_prev_slot(self) -> None:
        slots = self._slot_manager.all_slots()
        if len(slots) < 2:
            return
        ids  = [s.slot_id for s in slots]
        curr = self._slot_manager.active_slot_id
        try:
            idx = ids.index(curr)
        except ValueError:
            return
        self._slot_manager.set_active(ids[(idx - 1) % len(ids)])

    def _on_refresh_slot_after_batch(self, slot_id: int) -> None:
        """Called from BatchPanel thread-safe via after()."""
        if self._slot_manager.active_slot_id == slot_id:
            self._refresh_all_ui()

    # ====================================================================
    # Layout / panel toggles
    # ====================================================================

    def _set_layout(self, mode: str) -> None:
        """Switch between SINGLE / GRID / COMPARE view modes."""
        self._layout_mode = mode
        self._config.set("layout_mode", mode)

        if mode == LAYOUT_SINGLE:
            # Show image_viewer, hide layout_mgr
            self.layout_mgr.grid_remove()
            self.image_viewer.grid(
                row=1, column=1, sticky="nsew", padx=2, pady=2
            )
        else:
            # Show layout_mgr, hide image_viewer
            self.image_viewer.grid_remove()
            self.layout_mgr.grid(
                row=1, column=1, sticky="nsew", padx=2, pady=2
            )
            self.layout_mgr.set_layout(
                mode,
                self._slot_manager.all_slots(),
                self._slot_manager.active_slot_id,
            )

        if self.left_toolbar:
            self.left_toolbar.set_layout_active(mode)
        self._refresh_all_ui()

    def toggle_right_panel(self) -> None:
        if self._right_panel_visible:
            self.right_panel.grid_remove()
            self._right_panel_visible = False
        else:
            self.right_panel.grid(
                row=0, column=2, rowspan=2, sticky="nsew", padx=(0, 2), pady=2
            )
            self._right_panel_visible = True

    def _on_toggle_metadata_panel(self) -> None:
        """Toggle right panel and switch to Métadonnées tab (tab index 2)."""
        if not self._right_panel_visible:
            self.toggle_right_panel()

    def toggle_batch_panel(self) -> None:
        if self._batch_panel_visible:
            self.batch_panel.grid_remove()
            self._batch_panel_visible = False
        else:
            self.batch_panel.grid(
                row=3, column=0, columnspan=3, sticky="ew", padx=4, pady=(0, 4)
            )
            self._batch_panel_visible = True
            self.batch_panel.refresh(self._slot_manager.all_slots())

    # ====================================================================
    # Annotation callbacks (from RightPanel)
    # ====================================================================

    def _on_annotation_autosave(self, annotation: dict) -> None:
        """Debounced auto-save callback from RightPanel annotation tab."""
        slot = self._slot_manager.get_active()
        if slot is None or not slot.path:
            return
        fname = os.path.basename(slot.path)
        self._annotator.set_annotation(fname, annotation)
        if annotation.get("class_label"):
            self._classifier.assign_class(fname, annotation["class_label"])
            if slot:
                slot.class_label = annotation["class_label"]

    def _on_label_change(self, label: str) -> None:
        """Called when the class combobox in RightPanel changes."""
        slot = self._slot_manager.get_active()
        if slot is None or not slot.path:
            return
        fname = os.path.basename(slot.path)
        self._classifier.assign_class(fname, label)
        if slot:
            slot.class_label = label
        self._refresh_all_ui()

    def _quick_classify(self, n: int) -> None:
        """Assign class label n (from classifier's list) to active slot."""
        classes = self._classifier.list_classes()
        if not classes or n > len(classes):
            return
        label = classes[n - 1]
        self._on_label_change(label)

    # ====================================================================
    # Theme switching
    # ====================================================================

    def _on_toggle_theme(self) -> None:
        current = self._config.get("theme", THEME_DARK)
        new_theme = THEME_LIGHT if current == THEME_DARK else THEME_DARK
        self._config.set("theme", new_theme)
        self._current_palette = (
            LIGHT_PALETTE if new_theme == THEME_LIGHT else COLOR_PALETTE
        )
        cp = self._current_palette
        self.configure(bg=cp["bg_dark"])
        # Propagate to all child widgets
        if self.left_toolbar:
            self.left_toolbar.update_palette(cp)
        if self.slot_tabs:
            self.slot_tabs.update_palette(cp)
        if self.status_panel:
            self.status_panel.update_palette(cp)
        if self.layout_mgr:
            self.layout_mgr.update_palette(cp)
        if self.batch_panel:
            self.batch_panel.update_palette(cp)
        self._refresh_all_ui()

    # ====================================================================
    # Session state
    # ====================================================================

    def _load_session_state(self) -> None:
        """Restore slots from last session on startup."""
        records = self._slot_manager.load_session_state()
        for rec in records:
            path = rec.get("path", "")
            if not path or not os.path.isfile(path):
                continue
            img = self._loader.load_image(path)
            if img is None:
                continue
            slot_id = self._slot_manager.open_in_slot(path, img)
            slot = self._slot_manager.get_slot(slot_id)
            if slot:
                slot.class_label  = rec.get("class_label", "")
                slot.annotation   = rec.get("annotation", {})
                slot.session_paths = rec.get("session_paths", [path])
                slot.session_index = rec.get("session_index", 0)

    def _save_session_state(self) -> None:
        self._slot_manager.save_session_state()

    # ====================================================================
    # Helpers
    # ====================================================================

    def _build_metadata_dict(
        self, img: Image.Image, path: str
    ) -> dict:
        """Build a flat key→value dict from PIL image info and optional EXIF."""
        meta: dict = {}
        meta["Fichier"]     = os.path.basename(path)
        meta["Chemin"]      = path
        meta["Dimensions"]  = f"{img.width} × {img.height} px"
        meta["Mode"]        = img.mode
        meta["Format"]      = getattr(img, "format", "?") or "?"
        meta["Taille"]      = (
            f"{os.path.getsize(path) // 1024} KB"
            if os.path.isfile(path)
            else "?"
        )
        # PIL image info dict (includes EXIF for JPEG)
        for k, v in (img.info or {}).items():
            if isinstance(v, (str, int, float, bytes)):
                meta[str(k)] = str(v)[:120]
        # EXIF via Pillow
        try:
            exif = img.getexif()
            if exif:
                from PIL.ExifTags import TAGS
                for tag_id, value in exif.items():
                    tag = TAGS.get(tag_id, tag_id)
                    if isinstance(value, bytes):
                        value = value.decode("utf-8", errors="replace")
                    meta[f"EXIF.{tag}"] = str(value)[:120]
        except (AttributeError, Exception):
            pass
        return meta

    def update_title(self, filename: str = "") -> None:
        title = f"{APP_TITLE}  v{VERSION}"
        if filename:
            title += f" — {filename}"
        self.title(title)

    def _show_about(self) -> None:
        messagebox.showinfo(
            f"À propos de {APP_TITLE}",
            f"{APP_TITLE}\nVersion {VERSION}\n\n"
            "Outil professionnel de gestion et d'analyse d'images\n"
            "pour les projets de Machine Learning.",
        )

    def _show_log_viewer(self) -> None:
        from src.core.logger import LogViewerDialog
        LogViewerDialog(self, color_palette=self._current_palette)

    # ------------------------------------------------------------------
    # Tools — Export
    # ------------------------------------------------------------------

    def _on_export_format(self, fmt: str) -> None:
        """Run ExportEngine for the given format key."""
        from tkinter import filedialog
        from src.core.export_engine import ExportEngine

        slots = self._slot_manager.all_slots()
        if not slots:
            messagebox.showwarning("Export", "Aucune image chargée dans la session.")
            return

        out_dir = filedialog.askdirectory(
            title=f"Dossier de destination — Export {fmt.upper()}",
            parent=self,
        )
        if not out_dir:
            return

        images_dict: dict = {}
        for slot in slots:
            if slot.image is not None:
                fname = os.path.basename(slot.path) if slot.path else f"slot_{slot.slot_id}.jpg"
                images_dict[fname] = slot.image

        if not images_dict:
            messagebox.showwarning("Export", "Aucune image avec données valides.")
            return

        try:
            engine = ExportEngine(self._annotator, images_dict)
            result = engine.export(fmt, out_dir)
            if result.success:
                messagebox.showinfo(
                    "Export réussi",
                    f"Format : {result.format_name}\n"
                    f"Images : {result.n_images}\n"
                    f"Annotations : {result.n_annotations}\n"
                    f"Dossier : {result.output_path}",
                )
            else:
                messagebox.showerror(
                    "Export — erreurs",
                    "\n".join(result.errors) or "Erreur inconnue.",
                )
        except Exception as exc:
            messagebox.showerror("Export", str(exc))

    # ------------------------------------------------------------------
    # Tools — Annotation & Dataset panels
    # ------------------------------------------------------------------

    def _show_review_queue(self) -> None:
        from src.ui.review_queue_panel import ReviewQueuePanel
        ReviewQueuePanel(self, self._annotator, self._slot_manager.all_slots())

    def _show_dataset_health(self) -> None:
        from src.ui.dataset_health_dashboard import DatasetHealthDashboard
        slots = self._slot_manager.all_slots()
        images = {
            (os.path.basename(s.path) if s.path else f"slot_{s.slot_id}.jpg"): s.image
            for s in slots if s.image is not None
        }
        DatasetHealthDashboard(self, images, self._annotator)

    # ------------------------------------------------------------------
    # Tools — Pipeline Studio
    # ------------------------------------------------------------------

    def _show_pipeline_studio(self) -> None:
        from src.ui.pipeline_builder import PipelineBuilder
        PipelineBuilder(self)

    def _show_pipeline_run(self) -> None:
        from src.ui.pipeline_run_dialog import PipelineRunDialog
        PipelineRunDialog(self, self._annotator, self._slot_manager.all_slots())

    # ------------------------------------------------------------------
    # Tools — Review Studio
    # ------------------------------------------------------------------

    def _show_review_studio(self) -> None:
        from src.ui.review_studio import ReviewStudio
        ReviewStudio(self, self._annotator, self._slot_manager.all_slots())



    # ====================================================================
    # Quit
    # ====================================================================

    def _on_quit(self) -> None:
        # Check for unsaved modifications
        modified = [
            s for s in self._slot_manager.all_slots() if s.is_modified
        ]
        if modified:
            ans = messagebox.askyesnocancel(
                "Quitter",
                f"{len(modified)} image(s) non sauvegardée(s).\n"
                "Enregistrer avant de quitter ?",
            )
            if ans is None:   # Cancel
                return
            if ans:           # Yes
                self._on_save_all()

        # Persist config
        self._config.set("window_size", self.geometry())
        self._save_session_state()
        self.destroy()
