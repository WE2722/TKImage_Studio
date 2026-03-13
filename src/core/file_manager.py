"""
file_manager.py — File I/O operations for TkImage Studio.
Wraps Tkinter file dialogs and handles save/export logic.
"""

import csv
import json
import os
from tkinter import filedialog, messagebox
from typing import Optional
from PIL import Image

from src.utils.constants import IMAGE_EXTENSIONS
from src.utils.validators import is_valid_image


class FileManager:
    """Provides open/save dialog helpers that return PIL.Image objects."""

    _IMAGE_FILETYPES: list[tuple[str, str]] = [
        ("Images", " ".join(f"*{ext}" for ext in IMAGE_EXTENSIONS)),
        ("JPEG", "*.jpg *.jpeg"),
        ("PNG", "*.png"),
        ("BMP", "*.bmp"),
        ("TIFF", "*.tiff *.tif"),
        ("Tous les fichiers", "*.*"),
    ]

    # ------------------------------------------------------------------
    # Open dialogs
    # ------------------------------------------------------------------

    def open_image(self) -> tuple[Optional[Image.Image], Optional[str]]:
        """Show an open-file dialog; return (PIL.Image, path) or (None, None)."""
        path = filedialog.askopenfilename(
            title="Ouvrir une image",
            filetypes=self._IMAGE_FILETYPES,
        )
        if not path:
            return None, None
        if not is_valid_image(path):
            messagebox.showerror(
                "Format non supporté",
                f"Le fichier n'est pas une image supportée :\n{path}",
            )
            return None, None
        try:
            img = Image.open(path)
            img.load()   # force full decode so corrupt files raise now
            return img, path
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Erreur de lecture", f"Impossible d'ouvrir l'image :\n{exc}")
            return None, None

    def load_path(self, path: str) -> Optional[Image.Image]:
        """Load and fully decode an image from *path* without any dialog.
        Returns the PIL Image or None on failure.  Safe to call from a
        background thread (no Tkinter widgets touched).
        """
        try:
            img = Image.open(path)
            img.load()
            return img
        except Exception:  # noqa: BLE001
            return None

    def ask_open_path(self) -> Optional[str]:
        """Show an open-file dialog and return the chosen path (or None).
        Only the dialog is shown — no PIL loading occurs here.
        Must be called from the main thread.
        """
        path = filedialog.askopenfilename(
            title="Ouvrir une image",
            filetypes=self._IMAGE_FILETYPES,
        )
        if not path:
            return None
        if not is_valid_image(path):
            messagebox.showerror(
                "Format non supporté",
                f"Le fichier n'est pas une image supportée :\n{path}",
            )
            return None
        return path


        """Show a folder dialog; return a sorted list of valid image paths."""
        folder = filedialog.askdirectory(title="Ouvrir un dossier d'images")
        if not folder:
            return []
        try:
            entries = sorted(os.listdir(folder))
        except PermissionError as exc:
            messagebox.showerror("Accès refusé", f"Impossible de lire le dossier :\n{exc}")
            return []
        paths: list[str] = []
        for name in entries:
            full = os.path.join(folder, name)
            if is_valid_image(full):
                paths.append(full)
        if not paths:
            messagebox.showinfo(
                "Dossier vide",
                "Le dossier ne contient aucune image supportée.",
            )
        return paths

    # ------------------------------------------------------------------
    # Save dialogs
    # ------------------------------------------------------------------

    def save_image(self, image: Image.Image, path: str) -> bool:
        """Save *image* to *path* overwriting any existing file."""
        if not path:
            return False
        try:
            # Preserve format derived from extension; default PNG
            ext = os.path.splitext(path)[1].lower()
            fmt = _EXT_TO_FORMAT.get(ext, "PNG")
            save_kwargs: dict = {}
            if fmt == "JPEG":
                # JPEG cannot store alpha – convert to RGB
                img_to_save = image.convert("RGB") if image.mode in ("RGBA", "P") else image
            else:
                img_to_save = image
            img_to_save.save(path, format=fmt, **save_kwargs)
            return True
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Erreur de sauvegarde", f"Impossible d'enregistrer l'image :\n{exc}")
            return False

    def save_as_image(self, image: Image.Image) -> tuple[bool, str]:
        """Show a save-as dialog; return (success, path). path='' if cancelled."""
        path = filedialog.asksaveasfilename(
            title="Enregistrer sous…",
            defaultextension=".png",
            filetypes=self._IMAGE_FILETYPES,
        )
        if not path:
            return False, ""
        ok = self.save_image(image, path)
        return ok, path if ok else ""

    # ------------------------------------------------------------------
    # Export helpers
    # ------------------------------------------------------------------

    def export_json(self, data: dict | list, output_path: str) -> bool:
        """Write *data* as JSON to *output_path*."""
        try:
            os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            return True
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Erreur d'export JSON", str(exc))
            return False

    def export_csv(self, data: list[dict], output_path: str) -> bool:
        """Write *data* (list of dicts with identical keys) as CSV."""
        if not data:
            messagebox.showinfo("Export CSV", "Aucune donnée à exporter.")
            return False
        try:
            os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
            fieldnames = list(data[0].keys())
            with open(output_path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(data)
            return True
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Erreur d'export CSV", str(exc))
            return False


# Mapping of lowercase extension → Pillow format name
_EXT_TO_FORMAT: dict[str, str] = {
    ".jpg":  "JPEG",
    ".jpeg": "JPEG",
    ".png":  "PNG",
    ".bmp":  "BMP",
    ".gif":  "GIF",
    ".tiff": "TIFF",
    ".tif":  "TIFF",
    ".webp": "WEBP",
    ".ico":  "ICO",
    ".ppm":  "PPM",
    ".pgm":  "PPM",
}
