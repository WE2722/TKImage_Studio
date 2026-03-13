"""
config_manager.py — Persistent application configuration for TkImage Studio.
Loads and auto-saves settings to data/cache/config.json.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from src.utils.constants import (
    CONFIG_PATH,
    LAYOUT_SINGLE,
    MAX_RECENT_FILES,
    THEME_DARK,
    WINDOW_SIZE,
    ZOOM_STEP_DEFAULT,
)
from src.utils.helpers import get_project_root

logger = logging.getLogger(__name__)


class ConfigManager:
    """Loads and saves application settings to config.json.

    All public methods auto-persist after mutation.
    """

    _DEFAULTS: dict[str, Any] = {
        "theme":                 THEME_DARK,
        "last_directory":        "",
        "recent_files":          [],
        "window_size":           WINDOW_SIZE,
        "window_position":       "",
        "layout_mode":           LAYOUT_SINGLE,
        "default_export_folder": "",
        "zoom_step":             ZOOM_STEP_DEFAULT,
        "autosave_enabled":      True,
        "restore_session":       True,
        # ML / MLOps keys (Phase 1 hardening)
        "hf_token":              "",
        "mlflow_uri":            "",
        "dvc_enabled":           False,
        "sam_model_path":        "models/sam/sam2_t.pt",
        "gdino_model_path":      "models/gdino/gdino.pth",
        "clip_model_name":       "ViT-B/32",
        "last_pipeline_id":      "",
        "default_export_dir":    "data/exports/",
    }

    def __init__(self) -> None:
        root = get_project_root()
        self._config_path = os.path.join(root, CONFIG_PATH)
        self._data: dict[str, Any] = dict(self._DEFAULTS)
        self._load()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get(self, key: str, default: Any = None) -> Any:
        """Return the config value for *key*."""
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Update *key* to *value* and persist immediately."""
        self._data[key] = value
        self._save()

    def add_recent_file(self, path: str) -> None:
        """Add *path* to the recent files list (dedup, capped at MAX_RECENT_FILES)."""
        recents: list[str] = list(self._data.get("recent_files", []))
        if path in recents:
            recents.remove(path)
        recents.insert(0, path)
        self._data["recent_files"] = recents[:MAX_RECENT_FILES]
        self._save()

    def get_recent_files(self) -> list[str]:
        """Return recent files that still exist on disk."""
        return [p for p in self._data.get("recent_files", []) if os.path.isfile(p)]

    def set_last_directory(self, path: str) -> None:
        """Persist the last opened directory."""
        if path and os.path.isdir(path):
            self.set("last_directory", path)

    # ------------------------------------------------------------------
    # Token helpers (light obfuscation — NOT cryptographic security)
    # ------------------------------------------------------------------

    _XOR_KEY: int = 0x5A

    @classmethod
    def _obfuscate(cls, token: str) -> str:
        """XOR-scramble then base64-encode a token string."""
        import base64
        xored = bytes(b ^ cls._XOR_KEY for b in token.encode("utf-8"))
        return base64.b64encode(xored).decode("ascii")

    @classmethod
    def _deobfuscate(cls, encoded: str) -> str:
        """Reverse of _obfuscate."""
        import base64
        try:
            xored = base64.b64decode(encoded.encode("ascii"))
            return bytes(b ^ cls._XOR_KEY for b in xored).decode("utf-8")
        except Exception:  # noqa: BLE001
            return ""

    def set_hf_token(self, token: str) -> None:
        """Store HuggingFace token (lightly obfuscated)."""
        self.set("hf_token", self._obfuscate(token) if token else "")

    def get_hf_token(self) -> str:
        """Return the HuggingFace token in plain text."""
        encoded = self._data.get("hf_token", "")
        return self._deobfuscate(encoded) if encoded else ""

    # ------------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------------

    def reset_to_defaults(self) -> None:
        """Reset all config values to built-in defaults and persist."""
        self._data = dict(self._DEFAULTS)
        self._save()

    def get_last_directory(self) -> str:
        """Return the last opened directory, or '' if missing/gone."""
        d = self._data.get("last_directory", "")
        return d if d and os.path.isdir(d) else ""

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _load(self) -> None:
        if not os.path.isfile(self._config_path):
            return
        try:
            with open(self._config_path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                self._data.update(loaded)
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("config load failed: %s", exc)

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self._config_path), exist_ok=True)
            with open(self._config_path, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            logger.error("config save failed: %s", exc)
