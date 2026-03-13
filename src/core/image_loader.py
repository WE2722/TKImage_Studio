"""
image_loader.py — Session management and thumbnail cache for TkImage Studio.
Maintains the ordered list of images in a session and a bounded LRU cache
of PIL.Image thumbnails (avoids re-opening large files repeatedly).
"""

from __future__ import annotations

import os
from collections import OrderedDict
from typing import Optional

from PIL import Image

from src.utils.constants import LRU_CACHE_MAX, THUMBNAIL_SIZE
from src.utils.validators import is_valid_image


class ImageLoader:
    """Manages the active image session (an ordered list of paths).

    The loader keeps a cursor (*current_index*) and provides next/prev/go_to
    navigation.  A bounded LRU thumbnail cache avoids re-opening large files.
    """

    def __init__(self) -> None:
        self._paths: list[str] = []
        self._index: int = -1
        self._thumb_cache: OrderedDict[str, Image.Image] = OrderedDict()
        self._original_cache: OrderedDict[str, Image.Image] = OrderedDict()

    # ------------------------------------------------------------------
    # Session management
    # ------------------------------------------------------------------

    def load_session(self, paths: list[str]) -> None:
        """Replace the current session with a new list of image paths.

        Invalid/unreadable paths are silently discarded.
        """
        valid: list[str] = [p for p in paths if is_valid_image(p)]
        self._paths = valid
        self._index = 0 if valid else -1
        # Keep caches so navigating within the new session is fast if
        # paths overlap; but evict stale entries lazily.

    def add_paths(self, paths: list[str]) -> None:
        """Append new paths to the current session (deduplicating)."""
        existing = set(self._paths)
        for p in paths:
            if p not in existing and is_valid_image(p):
                self._paths.append(p)
                existing.add(p)
        if self._index == -1 and self._paths:
            self._index = 0

    def remove_current(self) -> None:
        """Remove the current image from the session."""
        if self._index < 0 or not self._paths:
            return
        del self._paths[self._index]
        if not self._paths:
            self._index = -1
        else:
            self._index = min(self._index, len(self._paths) - 1)

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def next(self) -> bool:
        """Advance to the next image. Returns False if already at end."""
        if self._index < len(self._paths) - 1:
            self._index += 1
            return True
        return False

    def prev(self) -> bool:
        """Go to the previous image. Returns False if already at start."""
        if self._index > 0:
            self._index -= 1
            return True
        return False

    def go_to(self, index: int) -> bool:
        """Jump to *index*. Returns False if index is out of range."""
        if 0 <= index < len(self._paths):
            self._index = index
            return True
        return False

    # ------------------------------------------------------------------
    # Accessors
    # ------------------------------------------------------------------

    @property
    def current_index(self) -> int:
        return self._index

    @property
    def total(self) -> int:
        return len(self._paths)

    @property
    def paths(self) -> list[str]:
        return list(self._paths)

    def current_path(self) -> Optional[str]:
        """Return the path of the current image, or None if session is empty."""
        if self._index < 0 or not self._paths:
            return None
        return self._paths[self._index]

    def load_image(self, path: str) -> Optional[Image.Image]:
        """Open and return a PIL.Image from *path*, or None on any error."""
        return self._open_image(path)

    def current_image(self) -> Optional[Image.Image]:
        """Open and return the current image; None if session empty or unreadable."""
        path = self.current_path()
        if not path:
            return None
        return self._open_image(path)

    def original_image(self, path: str) -> Optional[Image.Image]:
        """Return a fresh copy of the image at *path* (from disk or cache)."""
        return self._open_image(path)

    # ------------------------------------------------------------------
    # Thumbnail cache
    # ------------------------------------------------------------------

    def get_thumbnail(
        self,
        path: str,
        size: tuple[int, int] = THUMBNAIL_SIZE,
    ) -> Optional[Image.Image]:
        """Return a thumbnail of *path*, from LRU cache if available."""
        cache_key = f"{path}|{size[0]}x{size[1]}"
        if cache_key in self._thumb_cache:
            # Move to end (most-recently used)
            self._thumb_cache.move_to_end(cache_key)
            return self._thumb_cache[cache_key]

        img = self._open_image(path)
        if img is None:
            return None
        thumb = img.copy()
        thumb.thumbnail(size, Image.LANCZOS)
        self._lru_put(self._thumb_cache, cache_key, thumb)
        return thumb

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _open_image(self, path: str) -> Optional[Image.Image]:
        """Open and decode an image from disk; return None on any error."""
        try:
            img = Image.open(path)
            img.load()
            return img
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _lru_put(
        cache: OrderedDict,
        key: str,
        value: object,
        max_size: int = LRU_CACHE_MAX,
    ) -> None:
        """Insert *key → value* into the ordered dict, evicting LRU if full."""
        if key in cache:
            cache.move_to_end(key)
        cache[key] = value
        while len(cache) > max_size:
            cache.popitem(last=False)
