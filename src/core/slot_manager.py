"""
slot_manager.py — Multi-image slot management for TkImage Studio v2.0.

ImageSlot holds all state for one open image.
SlotManager orchestrates up to MAX_SLOTS slots simultaneously.
SlotManager is the SINGLE SOURCE OF TRUTH for all image state.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Callable, Optional

from PIL import Image

from src.utils.constants import MAX_SLOTS, UNDO_STACK_MAX
from src.utils.helpers import get_project_root
from src.utils.constants import SESSION_STATE_PATH


@dataclass
class ImageSlot:
    """All state associated with one open image slot."""

    slot_id: int
    pil_image: Optional[Image.Image]         = None
    original_image: Optional[Image.Image]    = None
    path: str                                = ""
    is_modified: bool                        = False
    undo_stack: list[Image.Image]            = field(default_factory=list)
    redo_stack: list[Image.Image]            = field(default_factory=list)
    annotation: dict                         = field(default_factory=dict)
    class_label: str                         = ""
    stats: dict                              = field(default_factory=dict)
    session_paths: list[str]                 = field(default_factory=list)
    session_index: int                       = -1

    @property
    def display_name(self) -> str:
        """Return a short display name for UI use."""
        return os.path.basename(self.path) if self.path else f"Slot {self.slot_id}"

    @property
    def has_image(self) -> bool:
        """True if this slot contains a valid image."""
        return self.pil_image is not None


class SlotManager:
    """Manages up to MAX_SLOTS concurrently open image slots.

    Parameters
    ----------
    on_change : Callable[[], None]
        Invoked on the main thread whenever slot state changes.
    """

    MAX_SLOTS: int = MAX_SLOTS

    def __init__(self, on_change: Optional[Callable[[], None]] = None) -> None:
        self._slots: dict[int, ImageSlot]    = {}
        self._active_slot_id: int            = -1
        self._on_change: Callable[[], None]  = on_change or (lambda: None)
        self._selected_ids: set[int]         = set()

    # ------------------------------------------------------------------
    # Slot lifecycle
    # ------------------------------------------------------------------

    def open_in_slot(
        self,
        path: str,
        pil_image: Image.Image,
        slot_id: Optional[int] = None,
    ) -> int:
        """Open *pil_image* from *path* in *slot_id* (auto-assigned if None).

        Returns the slot_id used.
        """
        if slot_id is None:
            slot_id = self._next_free_slot()
        if slot_id is None:
            raise RuntimeError(f"All {self.MAX_SLOTS} slots are full.")
        slot = ImageSlot(
            slot_id=slot_id,
            pil_image=pil_image.copy(),
            original_image=pil_image.copy(),
            path=path,
            session_paths=[path] if path else [],
            session_index=0 if path else -1,
        )
        self._slots[slot_id] = slot
        self._active_slot_id = slot_id
        self._on_change()
        return slot_id

    def open_folder_in_slot(
        self,
        paths: list[str],
        first_image: Image.Image,
        slot_id: Optional[int] = None,
    ) -> int:
        """Open a folder session in *slot_id*; *first_image* is shown first."""
        if slot_id is None:
            slot_id = self._next_free_slot()
        if slot_id is None:
            raise RuntimeError(f"All {self.MAX_SLOTS} slots are full.")
        path = paths[0] if paths else ""
        slot = ImageSlot(
            slot_id=slot_id,
            pil_image=first_image.copy(),
            original_image=first_image.copy(),
            path=path,
            session_paths=list(paths),
            session_index=0 if paths else -1,
        )
        self._slots[slot_id] = slot
        self._active_slot_id = slot_id
        self._on_change()
        return slot_id

    def close_slot(self, slot_id: int) -> bool:
        """Remove slot *slot_id*. Returns True if found and removed."""
        if slot_id not in self._slots:
            return False
        del self._slots[slot_id]
        self._selected_ids.discard(slot_id)
        if self._active_slot_id == slot_id:
            remaining = sorted(self._slots.keys())
            self._active_slot_id = remaining[0] if remaining else -1
        self._on_change()
        return True

    def close_all_slots(self) -> None:
        """Close every open slot."""
        self._slots.clear()
        self._selected_ids.clear()
        self._active_slot_id = -1
        self._on_change()

    def duplicate_slot(self, slot_id: int) -> Optional[int]:
        """Duplicate slot *slot_id* into a new slot. Returns new slot_id."""
        src = self._slots.get(slot_id)
        if src is None or not self.has_free_slot():
            return None
        new_id = self._next_free_slot()
        assert new_id is not None
        new_slot = ImageSlot(
            slot_id=new_id,
            pil_image=src.pil_image.copy() if src.pil_image else None,
            original_image=src.original_image.copy() if src.original_image else None,
            path=src.path,
            annotation=dict(src.annotation),
            class_label=src.class_label,
            session_paths=list(src.session_paths),
            session_index=src.session_index,
        )
        self._slots[new_id] = new_slot
        self._active_slot_id = new_id
        self._on_change()
        return new_id

    # ------------------------------------------------------------------
    # Accessors
    # ------------------------------------------------------------------

    def get_slot(self, slot_id: int) -> Optional[ImageSlot]:
        """Return the slot with *slot_id*, or None."""
        return self._slots.get(slot_id)

    def get_active(self) -> Optional[ImageSlot]:
        """Return the currently active slot, or None if no slots open."""
        return self._slots.get(self._active_slot_id)

    def set_active(self, slot_id: int) -> None:
        """Make *slot_id* the active slot."""
        if slot_id in self._slots:
            self._active_slot_id = slot_id
            self._on_change()

    @property
    def active_slot_id(self) -> int:
        """ID of the active slot, or -1 if none."""
        return self._active_slot_id

    def all_slots(self) -> list[ImageSlot]:
        """Return all open slots ordered by slot_id."""
        return [self._slots[k] for k in sorted(self._slots)]

    def selected_slots(self) -> list[ImageSlot]:
        """Return slots currently marked for batch operations."""
        return [
            self._slots[i]
            for i in sorted(self._selected_ids)
            if i in self._slots
        ]

    def set_selected(self, slot_ids: list[int]) -> None:
        """Replace the batch selection with *slot_ids*."""
        self._selected_ids = set(slot_ids) & set(self._slots.keys())

    def toggle_selected(self, slot_id: int) -> None:
        """Toggle batch-selection state for *slot_id*."""
        if slot_id in self._selected_ids:
            self._selected_ids.discard(slot_id)
        else:
            self._selected_ids.add(slot_id)

    def is_selected(self, slot_id: int) -> bool:
        """Return True if *slot_id* is batch-selected."""
        return slot_id in self._selected_ids

    @property
    def total_slots(self) -> int:
        """Number of currently open slots."""
        return len(self._slots)

    def has_free_slot(self) -> bool:
        """True if there is at least one free slot."""
        return len(self._slots) < self.MAX_SLOTS

    def next_slot_id(self) -> Optional[int]:
        """Return the slot_id after the active one (wraps around)."""
        ids = sorted(self._slots)
        if not ids:
            return None
        try:
            idx = ids.index(self._active_slot_id)
            return ids[(idx + 1) % len(ids)]
        except ValueError:
            return ids[0]

    def prev_slot_id(self) -> Optional[int]:
        """Return the slot_id before the active one (wraps around)."""
        ids = sorted(self._slots)
        if not ids:
            return None
        try:
            idx = ids.index(self._active_slot_id)
            return ids[(idx - 1) % len(ids)]
        except ValueError:
            return ids[-1]

    # ------------------------------------------------------------------
    # Image manipulation on slots
    # ------------------------------------------------------------------

    def set_image(self, slot_id: int, image: Image.Image) -> None:
        """Replace the working image in *slot_id* (does not push undo)."""
        slot = self._slots.get(slot_id)
        if slot:
            slot.pil_image = image.copy()

    def mark_modified(self, slot_id: int) -> None:
        """Mark the slot as having unsaved changes."""
        slot = self._slots.get(slot_id)
        if slot:
            slot.is_modified = True

    def mark_saved(self, slot_id: int) -> None:
        """Mark the slot as saved / clean."""
        slot = self._slots.get(slot_id)
        if slot:
            slot.is_modified = False

    # ------------------------------------------------------------------
    # Undo / Redo per slot
    # ------------------------------------------------------------------

    def push_state(self, slot_id: int, image: Image.Image) -> None:
        """Push *image* onto the undo stack for *slot_id*; clears redo."""
        slot = self._slots.get(slot_id)
        if slot is None:
            return
        slot.undo_stack.append(image.copy())
        if len(slot.undo_stack) > UNDO_STACK_MAX:
            slot.undo_stack.pop(0)
        slot.redo_stack.clear()

    def undo(self, slot_id: int) -> Optional[Image.Image]:
        """Undo for *slot_id*: pop undo → current, push current → redo."""
        slot = self._slots.get(slot_id)
        if slot is None or not slot.undo_stack:
            return None
        if slot.pil_image is not None:
            slot.redo_stack.append(slot.pil_image.copy())
        slot.pil_image = slot.undo_stack.pop().copy()
        return slot.pil_image

    def redo(self, slot_id: int) -> Optional[Image.Image]:
        """Redo for *slot_id*: pop redo → current, push current → undo."""
        slot = self._slots.get(slot_id)
        if slot is None or not slot.redo_stack:
            return None
        if slot.pil_image is not None:
            slot.undo_stack.append(slot.pil_image.copy())
        slot.pil_image = slot.redo_stack.pop().copy()
        return slot.pil_image

    # ------------------------------------------------------------------
    # Session navigation within a slot (folder mode)
    # ------------------------------------------------------------------

    def slot_next(self, slot_id: int) -> Optional[str]:
        """Advance cursor in slot's folder session. Returns new path or None."""
        slot = self._slots.get(slot_id)
        if slot is None or len(slot.session_paths) < 2:
            return None
        if slot.session_index < len(slot.session_paths) - 1:
            slot.session_index += 1
            slot.path = slot.session_paths[slot.session_index]
            return slot.path
        return None

    def slot_prev(self, slot_id: int) -> Optional[str]:
        """Move cursor back in slot's folder session. Returns new path or None."""
        slot = self._slots.get(slot_id)
        if slot is None or len(slot.session_paths) < 2:
            return None
        if slot.session_index > 0:
            slot.session_index -= 1
            slot.path = slot.session_paths[slot.session_index]
            return slot.path
        return None

    def slot_go_to(self, slot_id: int, index: int) -> Optional[str]:
        """Jump to *index* in slot's session. Returns new path or None."""
        slot = self._slots.get(slot_id)
        if slot is None or not (0 <= index < len(slot.session_paths)):
            return None
        slot.session_index = index
        slot.path = slot.session_paths[index]
        return slot.path

    # ------------------------------------------------------------------
    # Session state persistence
    # ------------------------------------------------------------------

    def save_session_state(self) -> None:
        """Persist all slot metadata to data/cache/session_state.json."""
        root = get_project_root()
        path = os.path.join(root, SESSION_STATE_PATH)
        state = []
        for slot in self.all_slots():
            state.append({
                "slot_id":       slot.slot_id,
                "path":          slot.path,
                "class_label":   slot.class_label,
                "annotation":    slot.annotation,
                "is_modified":   slot.is_modified,
                "session_paths": slot.session_paths,
                "session_index": slot.session_index,
            })
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"slots": state}, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def load_session_state(self) -> list[dict]:
        """Load saved slot metadata records. Returns [] on error."""
        root = get_project_root()
        path = os.path.join(root, SESSION_STATE_PATH)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data.get("slots", [])
        except (OSError, json.JSONDecodeError):
            return []

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _next_free_slot(self) -> Optional[int]:
        """Return the lowest available slot ID, or None if all full."""
        for i in range(1, self.MAX_SLOTS + 1):
            if i not in self._slots:
                return i
        return None
