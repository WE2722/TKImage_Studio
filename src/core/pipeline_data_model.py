"""
pipeline_data_model.py — Data model for TkImage Studio Pipeline Studio.

Defines the Pipeline and PipelineStep dataclasses and the PipelineLibrary,
which persists pipelines as JSON files under data/pipelines/.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Step types
# ---------------------------------------------------------------------------

STEP_FILTER         = "filter"
STEP_SAM_SEGMENT    = "sam_segment"
STEP_GDINO_DETECT   = "gdino_detect"
STEP_OPTICAL_FLOW   = "optical_flow"
STEP_QUALITY_CHECK  = "quality_check"
STEP_EXPORT         = "export"
STEP_CUSTOM         = "custom"

VALID_STEP_TYPES = {
    STEP_FILTER, STEP_SAM_SEGMENT, STEP_GDINO_DETECT,
    STEP_OPTICAL_FLOW, STEP_QUALITY_CHECK, STEP_EXPORT, STEP_CUSTOM,
}

# Human-readable labels shown in the builder UI
STEP_TYPE_LABELS: dict[str, str] = {
    STEP_FILTER:        "Filtre / Transformation",
    STEP_SAM_SEGMENT:   "Segmentation SAM",
    STEP_GDINO_DETECT:  "Détection GroundingDINO",
    STEP_OPTICAL_FLOW:  "Interpolation Optical Flow",
    STEP_QUALITY_CHECK: "Contrôle Qualité",
    STEP_EXPORT:        "Export Dataset",
    STEP_CUSTOM:        "Étape personnalisée",
}


# ---------------------------------------------------------------------------
# PipelineStep
# ---------------------------------------------------------------------------

@dataclass
class PipelineStep:
    """One step in a processing pipeline.

    Attributes
    ----------
    step_id   : unique identifier (auto-generated).
    step_type : one of VALID_STEP_TYPES.
    name      : human-readable label shown in the builder.
    params    : free-form dict of configuration values for this step.
    enabled   : whether this step is active during execution.
    """

    step_type : str
    name      : str
    params    : dict[str, Any] = field(default_factory=dict)
    enabled   : bool = True
    step_id   : str  = field(default_factory=lambda: str(uuid.uuid4())[:8])

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "PipelineStep":
        return cls(
            step_id   = d.get("step_id",   str(uuid.uuid4())[:8]),
            step_type = d["step_type"],
            name      = d["name"],
            params    = d.get("params", {}),
            enabled   = d.get("enabled", True),
        )


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

@dataclass
class Pipeline:
    """A named, ordered sequence of PipelineSteps.

    Attributes
    ----------
    pipeline_id  : unique identifier (auto-generated).
    name         : human-readable pipeline name.
    description  : optional longer description.
    steps        : ordered list of PipelineStep objects.
    tags         : list of user-defined tags.
    created_at   : ISO-8601 UTC creation timestamp.
    updated_at   : ISO-8601 UTC last-modified timestamp.
    """

    name         : str
    description  : str              = ""
    steps        : list[PipelineStep] = field(default_factory=list)
    tags         : list[str]          = field(default_factory=list)
    pipeline_id  : str                = field(default_factory=lambda: str(uuid.uuid4()))
    created_at   : str                = field(default_factory=lambda: _utcnow())
    updated_at   : str                = field(default_factory=lambda: _utcnow())

    # ── Mutation helpers ─────────────────────────────────────────────

    def add_step(self, step: PipelineStep) -> None:
        self.steps.append(step)
        self.updated_at = _utcnow()

    def remove_step(self, step_id: str) -> bool:
        before = len(self.steps)
        self.steps = [s for s in self.steps if s.step_id != step_id]
        changed = len(self.steps) < before
        if changed:
            self.updated_at = _utcnow()
        return changed

    def move_step(self, step_id: str, direction: int) -> bool:
        """Move a step up (direction=-1) or down (direction=+1)."""
        idx = next((i for i, s in enumerate(self.steps) if s.step_id == step_id), None)
        if idx is None:
            return False
        new_idx = idx + direction
        if new_idx < 0 or new_idx >= len(self.steps):
            return False
        self.steps[idx], self.steps[new_idx] = self.steps[new_idx], self.steps[idx]
        self.updated_at = _utcnow()
        return True

    def get_step(self, step_id: str) -> PipelineStep | None:
        return next((s for s in self.steps if s.step_id == step_id), None)

    def enabled_steps(self) -> list[PipelineStep]:
        return [s for s in self.steps if s.enabled]

    # ── Serialisation ────────────────────────────────────────────────

    def to_dict(self) -> dict:
        d = {
            "pipeline_id": self.pipeline_id,
            "name":        self.name,
            "description": self.description,
            "tags":        self.tags,
            "created_at":  self.created_at,
            "updated_at":  self.updated_at,
            "steps":       [s.to_dict() for s in self.steps],
        }
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Pipeline":
        steps = [PipelineStep.from_dict(sd) for sd in d.get("steps", [])]
        return cls(
            pipeline_id  = d.get("pipeline_id", str(uuid.uuid4())),
            name         = d["name"],
            description  = d.get("description", ""),
            steps        = steps,
            tags         = d.get("tags", []),
            created_at   = d.get("created_at", _utcnow()),
            updated_at   = d.get("updated_at", _utcnow()),
        )


# ---------------------------------------------------------------------------
# PipelineLibrary
# ---------------------------------------------------------------------------

class PipelineLibrary:
    """Persists pipelines as individual JSON files in a directory.

    Parameters
    ----------
    library_dir : directory path where pipeline JSON files are stored.
                  Created automatically if it does not exist.
    """

    def __init__(self, library_dir: str = "data/pipelines") -> None:
        self._dir = library_dir
        os.makedirs(self._dir, exist_ok=True)

    # ── CRUD ────────────────────────────────────────────────────────

    def save(self, pipeline: Pipeline) -> None:
        """Persist *pipeline* to disk, creating or overwriting its file."""
        pipeline.updated_at = _utcnow()
        path = self._path_for(pipeline.pipeline_id)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(pipeline.to_dict(), fh, ensure_ascii=False, indent=2)
            logger.debug("Pipeline saved: %s → %s", pipeline.name, path)
        except OSError as exc:
            logger.error("Failed to save pipeline %s: %s", pipeline.pipeline_id, exc)
            raise

    def load(self, pipeline_id: str) -> Pipeline:
        """Load pipeline by *pipeline_id*; raises FileNotFoundError if missing."""
        path = self._path_for(pipeline_id)
        with open(path, "r", encoding="utf-8") as fh:
            return Pipeline.from_dict(json.load(fh))

    def delete(self, pipeline_id: str) -> bool:
        """Delete a pipeline file; returns True if it existed."""
        path = self._path_for(pipeline_id)
        if os.path.isfile(path):
            os.remove(path)
            return True
        return False

    def list_all(self) -> list[Pipeline]:
        """Return all pipelines sorted by updated_at descending."""
        pipelines: list[Pipeline] = []
        for fname in os.listdir(self._dir):
            if fname.endswith(".json"):
                try:
                    with open(os.path.join(self._dir, fname), "r", encoding="utf-8") as fh:
                        pipelines.append(Pipeline.from_dict(json.load(fh)))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Could not load pipeline file %s: %s", fname, exc)
        pipelines.sort(key=lambda p: p.updated_at, reverse=True)
        return pipelines

    def find_by_name(self, name: str) -> Pipeline | None:
        """Return the first pipeline whose name matches (case-insensitive)."""
        name_lower = name.lower()
        for p in self.list_all():
            if p.name.lower() == name_lower:
                return p
        return None

    # ── Internal helpers ────────────────────────────────────────────

    def _path_for(self, pipeline_id: str) -> str:
        return os.path.join(self._dir, f"{pipeline_id}.json")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()
