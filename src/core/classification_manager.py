"""
classification_manager.py — Image class-label assignments for TkImage Studio v2.0.
Stores filename → class_name mappings and auto-persists to
data/labels/session_labels.json.
"""

from __future__ import annotations

import json
import os
from typing import Optional

from src.utils.constants import SESSION_LABELS_PATH
from src.utils.helpers import base_filename, get_project_root


class ClassificationManager:
    """Maintains a mapping of image filenames to their class labels.

    Internal structure: {"cat.jpg": "chat", "dog.jpg": "chien", ...}
    """

    def __init__(self, session_path: Optional[str] = None) -> None:
        self._root: str = get_project_root()
        self._session_path: str = session_path or SESSION_LABELS_PATH
        self._data: dict[str, str] = {}
        self._load_from_disk()

    # ------------------------------------------------------------------
    # Key normalisation
    # ------------------------------------------------------------------

    def _key(self, filename: str) -> str:
        """Return the canonical dict key for *filename* (basename only)."""
        return base_filename(filename) if (os.sep in filename or "/" in filename) else filename

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def assign_class(self, filename: str, class_name: str) -> None:
        """Assign *class_name* to *filename* and persist."""
        key = self._key(filename)
        if class_name:
            self._data[key] = class_name
        else:
            self._data.pop(key, None)
        self._persist()

    def get_class(self, filename: str) -> str:
        """Return the class name for *filename*, or '' if unassigned."""
        return self._data.get(self._key(filename), "")

    def delete_class(self, filename: str) -> None:
        """Remove the class assignment for *filename*."""
        self._data.pop(self._key(filename), None)
        self._persist()

    def list_classes(self) -> list[str]:
        """Return a sorted list of unique class names currently in use."""
        return sorted(set(self._data.values()))

    def images_per_class(self) -> dict[str, int]:
        """Return {class_name: count} for all assigned images."""
        counts: dict[str, int] = {}
        for cls in self._data.values():
            counts[cls] = counts.get(cls, 0) + 1
        return counts

    def all_labels(self) -> dict[str, str]:
        """Return a snapshot of the full label mapping."""
        return dict(self._data)

    def class_color(self, class_name: str) -> str:
        """Return a deterministic hex colour for *class_name* (for badges)."""
        palette = [
            "#7c6af7", "#a6e3a1", "#f9e2af", "#f38ba8",
            "#89b4fa", "#cba6f7", "#a6d3a0", "#fab387",
        ]
        if not class_name:
            return "#6c7086"
        idx = hash(class_name) % len(palette)
        return palette[idx]

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _persist(self) -> None:
        path = os.path.join(self._root, self._session_path)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            print(f"[ClassificationManager] persist error: {exc}")

    def _load_from_disk(self) -> None:
        path = os.path.join(self._root, self._session_path)
        if not os.path.isfile(path):
            return
        try:
            with open(path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                self._data = {k: str(v) for k, v in loaded.items()}
        except (json.JSONDecodeError, OSError):
            self._data = {}
