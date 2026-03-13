"""
sam_engine.py — Segment Anything Model 2 (SAM 2) integration for TkImage Studio.

Provides graceful degradation: if torch / sam2 are not installed the engine
still loads but all predict methods raise RuntimeError with a friendly message
instead of crashing the application.

Usage (example):
    engine = SAMEngine(model_path="models/sam/sam2_t.pt", device="cpu")
    masks = engine.predict_from_point(pil_image, point_xy=(120, 80))
"""

from __future__ import annotations

import logging
import os
from typing import Any, Optional

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

_SAM_AVAILABLE = False
try:
    import torch  # noqa: F401
    _SAM_AVAILABLE = True
except ImportError:
    pass

# Expected imports when SAM 2 is properly installed
# from sam2.build_sam import build_sam2
# from sam2.sam2_image_predictor import SAM2ImagePredictor


class SAMEngine:
    """Lazy-loading wrapper around SAM 2 image predictor.

    The model is only loaded from disk on the first call to any predict_*
    method to keep startup time fast.
    """

    def __init__(
        self,
        model_path: str = "models/sam/sam2_t.pt",
        config_name: str = "sam2_hiera_tiny",
        device: Optional[str] = None,
    ) -> None:
        self._model_path = model_path
        self._config_name = config_name
        self._device = device or ("cuda" if self._cuda_available() else "cpu")
        self._predictor: Any = None
        self._loaded = False

    # ------------------------------------------------------------------
    # Public predict API
    # ------------------------------------------------------------------

    def predict_from_point(
        self,
        image: Image.Image,
        point_xy: tuple[int, int],
        label: int = 1,
    ) -> list[np.ndarray]:
        """Return a list of binary mask arrays (H×W bool) for a click point.

        Parameters
        ----------
        image : PIL.Image.Image
        point_xy : (x, y) pixel coordinate of click
        label : 1 = foreground click, 0 = background click
        """
        self._ensure_loaded()
        arr = np.array(image.convert("RGB"))
        self._predictor.set_image(arr)
        pts = np.array([[point_xy[0], point_xy[1]]], dtype=np.float32)
        labels = np.array([label], dtype=np.int32)
        masks, scores, _ = self._predictor.predict(
            point_coords=pts,
            point_labels=labels,
            multimask_output=True,
        )
        # Sort by score descending so masks[0] is best
        order = np.argsort(scores)[::-1]
        logger.debug("SAM predict_from_point: %d masks (best score=%.3f)",
                     len(masks), scores[order[0]])
        return [masks[i] for i in order]

    def predict_from_box(
        self,
        image: Image.Image,
        box_xyxy: tuple[int, int, int, int],
    ) -> list[np.ndarray]:
        """Return masks for the given bounding-box prompt.

        Parameters
        ----------
        box_xyxy : (x1, y1, x2, y2) in pixel coords
        """
        self._ensure_loaded()
        arr = np.array(image.convert("RGB"))
        self._predictor.set_image(arr)
        box = np.array(box_xyxy, dtype=np.float32)
        masks, scores, _ = self._predictor.predict(
            box=box,
            multimask_output=True,
        )
        order = np.argsort(scores)[::-1]
        logger.debug("SAM predict_from_box: %d masks", len(masks))
        return [masks[i] for i in order]

    def predict_from_points(
        self,
        image: Image.Image,
        points_xy: list[tuple[int, int]],
        labels: list[int],
    ) -> list[np.ndarray]:
        """Multi-point prompt variant."""
        self._ensure_loaded()
        arr = np.array(image.convert("RGB"))
        self._predictor.set_image(arr)
        pts = np.array(points_xy, dtype=np.float32)
        lbs = np.array(labels, dtype=np.int32)
        masks, scores, _ = self._predictor.predict(
            point_coords=pts,
            point_labels=lbs,
            multimask_output=True,
        )
        order = np.argsort(scores)[::-1]
        return [masks[i] for i in order]

    def mask_to_polygon(self, mask: np.ndarray) -> list[list[int]]:
        """Convert a binary H×W mask to the largest contour polygon.

        Returns a list of [x, y] pairs, or [] if no contour found.
        Requires opencv-python; falls back to bbox outline if unavailable.
        """
        try:
            import cv2  # noqa: PLC0415
            contours, _ = cv2.findContours(
                mask.astype(np.uint8),
                cv2.RETR_EXTERNAL,
                cv2.CHAIN_APPROX_SIMPLE,
            )
            if not contours:
                return []
            largest = max(contours, key=cv2.contourArea)
            return [[int(p[0][0]), int(p[0][1])] for p in largest]
        except ImportError:
            # Fallback: bounding box polygon
            ys, xs = np.where(mask)
            if len(xs) == 0:
                return []
            x1, x2 = int(xs.min()), int(xs.max())
            y1, y2 = int(ys.min()), int(ys.max())
            return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]

    def mask_to_bbox(self, mask: np.ndarray) -> list[float]:
        """Return [x1, y1, x2, y2] tight bounding box from a binary mask."""
        ys, xs = np.where(mask)
        if len(xs) == 0:
            return [0.0, 0.0, 0.0, 0.0]
        return [float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())]

    # ------------------------------------------------------------------
    # Lazy loading
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if not _SAM_AVAILABLE:
            raise RuntimeError(
                "SAM 2 n'est pas installé. "
                "Installez torch puis : pip install git+https://github.com/facebookresearch/sam2"
            )
        if not os.path.isfile(self._model_path):
            raise RuntimeError(
                f"Modèle SAM introuvable : {self._model_path}\n"
                "Téléchargez sam2_hiera_tiny.pt dans models/sam/"
            )
        logger.info("Chargement SAM 2 depuis %s (device=%s)…", self._model_path, self._device)
        try:
            import torch  # noqa: PLC0415
            from sam2.build_sam import build_sam2  # type: ignore[import]
            from sam2.sam2_image_predictor import SAM2ImagePredictor  # type: ignore[import]
            sam_model = build_sam2(self._config_name, self._model_path,
                                   device=self._device)
            self._predictor = SAM2ImagePredictor(sam_model)
            self._loaded = True
            logger.info("SAM 2 chargé avec succès.")
        except Exception as exc:
            logger.exception("Échec du chargement SAM 2")
            raise RuntimeError(f"Impossible de charger SAM 2 : {exc}") from exc

    @staticmethod
    def _cuda_available() -> bool:
        try:
            import torch  # noqa: PLC0415
            return torch.cuda.is_available()
        except ImportError:
            return False

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    @property
    def is_available(self) -> bool:
        """True if the model file exists and torch is installed."""
        return _SAM_AVAILABLE and os.path.isfile(self._model_path)

    @property
    def is_loaded(self) -> bool:
        return self._loaded
