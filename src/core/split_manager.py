"""
split_manager.py — Dataset train/validation/test splitter for TkImage Studio.

Features:
  • Stratified split by class label (balanced across splits)
  • Simple random split
  • Fixed random seed for reproducibility
  • Persists split manifest to data/splits/

Usage:
    sm = SplitManager()
    splits = sm.split(
        items={"img1.jpg": "cat", "img2.jpg": "dog", ...},
        ratios=(0.7, 0.15, 0.15),
        seed=42,
        stratified=True,
    )
    sm.save(splits, name="v1")
"""

from __future__ import annotations

import json
import logging
import os
import random
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from src.utils.constants import DATASET_SPLITS_PATH
from src.utils.helpers import get_project_root

logger = logging.getLogger(__name__)


@dataclass
class DatasetSplit:
    """Container for a 3-way dataset split."""
    name: str
    train: list[str]      = field(default_factory=list)
    val:   list[str]      = field(default_factory=list)
    test:  list[str]      = field(default_factory=list)
    ratios: tuple[float, float, float] = (0.7, 0.15, 0.15)
    stratified: bool      = False
    seed: int             = 42
    label_map: dict[str, str] = field(default_factory=dict)  # filename → label

    @property
    def total(self) -> int:
        return len(self.train) + len(self.val) + len(self.test)

    def summary(self) -> dict[str, int]:
        return {"train": len(self.train), "val": len(self.val), "test": len(self.test)}


class SplitManager:
    """Creates and persists dataset splits."""

    def __init__(self, splits_dir: Optional[str] = None) -> None:
        root = get_project_root()
        self._splits_dir = splits_dir or os.path.join(root, DATASET_SPLITS_PATH)
        os.makedirs(self._splits_dir, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def split(
        self,
        items: dict[str, str],
        ratios: tuple[float, float, float] = (0.7, 0.15, 0.15),
        seed: int = 42,
        stratified: bool = True,
        name: str = "default",
    ) -> DatasetSplit:
        """Create a dataset split.

        Parameters
        ----------
        items : {filename: class_label}
        ratios : (train, val, test) must sum to ≤ 1.0
        seed : RNG seed for reproducibility
        stratified : balance classes across splits

        Returns
        -------
        DatasetSplit
        """
        _validate_ratios(ratios)
        rng = random.Random(seed)
        split = DatasetSplit(
            name=name, ratios=ratios, stratified=stratified,
            seed=seed, label_map=dict(items),
        )

        if stratified:
            by_class: dict[str, list[str]] = defaultdict(list)
            for fn, lbl in items.items():
                by_class[lbl].append(fn)
            for lbl, fns in by_class.items():
                rng.shuffle(fns)
                tr, v, te = _partition(fns, ratios, rng)
                split.train.extend(tr)
                split.val.extend(v)
                split.test.extend(te)
        else:
            all_fns = list(items.keys())
            rng.shuffle(all_fns)
            split.train, split.val, split.test = _partition(all_fns, ratios, rng)

        logger.info(
            "Split '%s': train=%d, val=%d, test=%d",
            name, len(split.train), len(split.val), len(split.test),
        )
        return split

    def save(self, split: DatasetSplit) -> str:
        """Persist *split* as JSON. Returns the output file path."""
        path = os.path.join(self._splits_dir, f"{split.name}.json")
        data = {
            "name":       split.name,
            "train":      split.train,
            "val":        split.val,
            "test":       split.test,
            "ratios":     list(split.ratios),
            "stratified": split.stratified,
            "seed":       split.seed,
            "label_map":  split.label_map,
            "summary":    split.summary(),
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        logger.info("Split sauvegardé : %s", path)
        return path

    def load(self, name: str) -> Optional[DatasetSplit]:
        """Load a previously saved split by *name*."""
        path = os.path.join(self._splits_dir, f"{name}.json")
        if not os.path.isfile(path):
            logger.warning("Split introuvable : %s", path)
            return None
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            return DatasetSplit(
                name=data["name"],
                train=data["train"],
                val=data["val"],
                test=data["test"],
                ratios=tuple(data["ratios"]),  # type: ignore[arg-type]
                stratified=data.get("stratified", False),
                seed=data.get("seed", 42),
                label_map=data.get("label_map", {}),
            )
        except (OSError, KeyError, json.JSONDecodeError) as exc:
            logger.error("Erreur de lecture du split %s : %s", name, exc)
            return None

    def list_splits(self) -> list[str]:
        """Return names of all saved splits."""
        try:
            return [
                f[:-5] for f in os.listdir(self._splits_dir)
                if f.endswith(".json")
            ]
        except OSError:
            return []

    def delete(self, name: str) -> bool:
        """Delete a saved split by *name*."""
        path = os.path.join(self._splits_dir, f"{name}.json")
        try:
            os.remove(path)
            return True
        except OSError:
            return False

    # ------------------------------------------------------------------
    # Quick export helpers
    # ------------------------------------------------------------------

    def export_yolo_structure(
        self, split: DatasetSplit, output_dir: str
    ) -> None:
        """Create YOLO-style folder structure (symlinks / dir listing only).

        Creates the directory layout:
            output_dir/
              images/train/  images/val/  images/test/
              labels/train/  labels/val/  labels/test/
        and writes a manifest.txt per split with the filenames.
        """
        for subset in ("train", "val", "test"):
            fns = getattr(split, subset)
            for subdir in ("images", "labels"):
                d = os.path.join(output_dir, subdir, subset)
                os.makedirs(d, exist_ok=True)
            manifest_path = os.path.join(output_dir, "images", subset, "manifest.txt")
            with open(manifest_path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(fns))
        logger.info("Structure YOLO créée dans %s", output_dir)


# ---------------------------------------------------------------------------
# Module helpers
# ---------------------------------------------------------------------------

def _validate_ratios(ratios: tuple[float, float, float]) -> None:
    if len(ratios) != 3:
        raise ValueError("ratios must be a 3-tuple (train, val, test)")
    if not (0.0 < sum(ratios) <= 1.0):
        raise ValueError(f"ratios must sum to ≤ 1.0, got {sum(ratios):.3f}")


def _partition(
    items: list[str],
    ratios: tuple[float, float, float],
    _rng: random.Random,
) -> tuple[list[str], list[str], list[str]]:
    """Split *items* into (train, val, test) per *ratios*."""
    n = len(items)
    n_train = int(n * ratios[0])
    n_val   = int(n * ratios[1])
    train = items[:n_train]
    val   = items[n_train:n_train + n_val]
    test  = items[n_train + n_val:]
    return train, val, test
