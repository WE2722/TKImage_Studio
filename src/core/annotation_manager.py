"""
annotation_manager.py — Per-image annotation storage for TkImage Studio v2.0.
Annotations are kept in memory and automatically persisted to
data/annotations/session.json on every write.
Supports templates and per-image copy operations.

Phase 2 additions:
  - status field: "pending" | "accepted" | "rejected" | "needs_edit"
  - source field: "manual" | "sam" | "gdino" | "interpolated"
  - confidence: float 0–1 (ML model confidence, None for manual)
  - reviewed_at: ISO datetime string when last reviewed
  - history: list of previous annotation snapshots (for audit trail)
"""

from __future__ import annotations

import csv
import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Optional

from src.utils.constants import (
    SESSION_ANNOTATIONS_PATH,
    ANNOTATION_TEMPLATES_PATH,
)
from src.utils.helpers import base_filename, get_project_root

logger = logging.getLogger(__name__)

# Review status literals
STATUS_PENDING    = "pending"
STATUS_ACCEPTED   = "accepted"
STATUS_REJECTED   = "rejected"
STATUS_NEEDS_EDIT = "needs_edit"
VALID_STATUSES    = {STATUS_PENDING, STATUS_ACCEPTED, STATUS_REJECTED, STATUS_NEEDS_EDIT}

# Source literals
SOURCE_MANUAL      = "manual"
SOURCE_SAM         = "sam"
SOURCE_GDINO       = "gdino"
SOURCE_INTERPOLATED = "interpolated"


class AnnotationManager:
    """Stores and persists per-image annotations with template support.

    Internal data structure:
        {
            "filename.jpg": {
                "description": str,
                "note":        str,   # e.g. "3" for 3/5 stars
                "tags":        list[str],
                "zone_coords": list | None,
            },
            ...
        }
    """

    def __init__(self, session_path: Optional[str] = None) -> None:
        self._root: str = get_project_root()
        self._session_path: str = session_path or SESSION_ANNOTATIONS_PATH
        self._templates_path: str = ANNOTATION_TEMPLATES_PATH
        self._data: dict[str, dict] = {}
        self._templates: dict[str, dict] = {}
        self._load_from_disk()
        self._load_templates()

    # ------------------------------------------------------------------
    # Key normalisation
    # ------------------------------------------------------------------

    def _key(self, filename: str) -> str:
        """Return the canonical dict key for *filename* (basename only)."""
        return base_filename(filename) if (os.sep in filename or "/" in filename) else filename

    # ------------------------------------------------------------------
    # Public API — annotations
    # ------------------------------------------------------------------

    def set_annotation(
        self,
        filename: str,
        description: str = "",
        note: str = "",
        tags: Optional[list[str]] = None,
        zone_coords: Optional[tuple | list] = None,
        status: str = STATUS_PENDING,
        source: str = SOURCE_MANUAL,
        confidence: Optional[float] = None,
    ) -> None:
        """Create or update the annotation for *filename* and persist."""
        key = self._key(filename)
        old = dict(self._data.get(key, {}))
        # Preserve history
        history: list[dict] = list(old.get("history", []))
        if old:
            snapshot = {k: v for k, v in old.items() if k != "history"}
            snapshot["archived_at"] = _utcnow()
            history.append(snapshot)

        self._data[key] = {
            "description": description,
            "note":        note,
            "tags":        list(tags) if tags else [],
            "zone_coords": list(zone_coords) if zone_coords else None,
            "status":      status if status in VALID_STATUSES else STATUS_PENDING,
            "source":      source,
            "confidence":  confidence,
            "reviewed_at": None,
            "history":     history,
        }
        self._persist()

    def update_annotation_field(self, filename: str, **fields: Any) -> None:
        """Partially update one or more fields without resetting others.

        Useful for changing status/confidence without rewriting the whole record.
        """
        key = self._key(filename)
        entry = self._data.setdefault(key, {
            "description": "", "note": "", "tags": [],
            "zone_coords": None, "status": STATUS_PENDING,
            "source": SOURCE_MANUAL, "confidence": None,
            "reviewed_at": None, "history": [],
        })
        for k, v in fields.items():
            if k == "status" and v not in VALID_STATUSES:
                logger.warning("Invalid annotation status %r — ignoring", v)
                continue
            entry[k] = v
        self._persist()

    def get_annotation(self, filename: str) -> dict:
        """Return the annotation dict for *filename*, or empty dict."""
        return dict(self._data.get(self._key(filename), {}))

    def delete_annotation(self, filename: str) -> None:
        """Remove the annotation for *filename* (silently if absent)."""
        self._data.pop(self._key(filename), None)
        self._persist()

    def copy_annotation(self, src_filename: str, dst_filename: str) -> None:
        """Copy the annotation from *src_filename* to *dst_filename*."""
        ann = self.get_annotation(src_filename)
        if ann:
            self.set_annotation(
                dst_filename,
                description=ann.get("description", ""),
                note=ann.get("note", ""),
                tags=list(ann.get("tags", [])),
                zone_coords=ann.get("zone_coords"),
                status=ann.get("status", STATUS_PENDING),
                source=ann.get("source", SOURCE_MANUAL),
                confidence=ann.get("confidence"),
            )

    def accept_annotation(self, filename: str) -> None:
        """Mark an annotation as accepted and record reviewed_at."""
        self.update_annotation_field(
            filename,
            status=STATUS_ACCEPTED,
            reviewed_at=_utcnow(),
        )

    def reject_annotation(self, filename: str) -> None:
        """Mark an annotation as rejected and record reviewed_at."""
        self.update_annotation_field(
            filename,
            status=STATUS_REJECTED,
            reviewed_at=_utcnow(),
        )

    def flag_for_edit(self, filename: str) -> None:
        """Mark annotation as needing further editing."""
        self.update_annotation_field(
            filename,
            status=STATUS_NEEDS_EDIT,
            reviewed_at=_utcnow(),
        )

    def get_by_status(self, status: str) -> dict[str, dict]:
        """Return all annotations with the given status."""
        return {
            k: v for k, v in self._data.items()
            if v.get("status") == status
        }

    def pending_review_count(self) -> int:
        """Return number of annotations with status 'pending'."""
        return sum(1 for v in self._data.values() if v.get("status") == STATUS_PENDING)

    def all_annotations(self) -> dict[str, dict]:
        """Return a snapshot of the entire annotation store."""
        return dict(self._data)

    def annotated_count(self) -> int:
        """Return the number of filenames with a non-empty annotation."""
        return sum(
            1 for v in self._data.values()
            if v.get("description") or v.get("note") or v.get("tags")
        )

    # ------------------------------------------------------------------
    # Public API — templates
    # ------------------------------------------------------------------

    def save_template(self, name: str, annotation: dict) -> None:
        """Save *annotation* as a named template and persist."""
        self._templates[name] = dict(annotation)
        self._persist_templates()

    def load_template(self, name: str) -> Optional[dict]:
        """Return the annotation template with *name*, or None."""
        t = self._templates.get(name)
        return dict(t) if t else None

    def list_templates(self) -> list[str]:
        """Return a sorted list of template names."""
        return sorted(self._templates)

    def apply_template(self, filename: str, template_name: str) -> bool:
        """Apply *template_name* to *filename*. Returns True on success."""
        tmpl = self.load_template(template_name)
        if tmpl is None:
            return False
        self.set_annotation(
            filename,
            description=tmpl.get("description", ""),
            note=tmpl.get("note", ""),
            tags=list(tmpl.get("tags", [])),
        )
        return True

    def delete_template(self, name: str) -> None:
        """Remove a template by *name*."""
        self._templates.pop(name, None)
        self._persist_templates()

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def export_json(self, output_path: str) -> bool:
        """Write annotations to *output_path* as JSON."""
        try:
            os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=2)
            return True
        except OSError as exc:
            print(f"[AnnotationManager] export_json error: {exc}")
            return False

    def export_csv(self, output_path: str) -> bool:
        """Write annotations to *output_path* as CSV."""
        try:
            os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
            rows = [
                {
                    "filename":    fname,
                    "description": ann.get("description", ""),
                    "note":        ann.get("note", ""),
                    "tags":        "|".join(ann.get("tags", [])),
                    "zone_coords": str(ann.get("zone_coords", "")),
                }
                for fname, ann in self._data.items()
            ]
            if not rows:
                return True
            with open(output_path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            return True
        except OSError as exc:
            print(f"[AnnotationManager] export_csv error: {exc}")
            return False

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _persist(self) -> None:
        """Write current annotations to the session JSON file."""
        path = os.path.join(self._root, self._session_path)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            print(f"[AnnotationManager] persist error: {exc}")

    def _load_from_disk(self) -> None:
        """Load existing session JSON; silently ignore errors."""
        path = os.path.join(self._root, self._session_path)
        if not os.path.isfile(path):
            return
        try:
            with open(path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                self._data = loaded
        except (json.JSONDecodeError, OSError):
            self._data = {}

    def _persist_templates(self) -> None:
        """Write templates to the templates JSON file."""
        path = os.path.join(self._root, self._templates_path)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(self._templates, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            print(f"[AnnotationManager] persist_templates error: {exc}")

    def _load_templates(self) -> None:
        """Load templates from disk; silently ignore errors."""
        path = os.path.join(self._root, self._templates_path)
        if not os.path.isfile(path):
            return
        try:
            with open(path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                self._templates = loaded
        except (json.JSONDecodeError, OSError):
            self._templates = {}


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def _utcnow() -> str:
    """Return the current UTC time as an ISO 8601 string."""
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
