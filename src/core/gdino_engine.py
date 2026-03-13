"""
gdino_engine.py — Grounding DINO text-prompt object detection for TkImage Studio.

Provides graceful degradation when transformers / groundingdino are absent.
All detection results are returned as a list of dicts:
    {"bbox": [x1, y1, x2, y2], "label": str, "score": float}

Usage:
    engine = GDINOEngine(model_path="models/gdino/gdino.pth")
    detections = engine.detect(pil_image, prompt="cat . dog . person")
"""

from __future__ import annotations

import logging
import os
from typing import Any, Optional

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

# Detection result type alias
Detection = dict[str, Any]   # {"bbox": [x1,y1,x2,y2], "label": str, "score": float}

_GDINO_AVAILABLE = False
try:
    import torch  # noqa: F401
    _GDINO_AVAILABLE = True
except ImportError:
    pass


class GDINOEngine:
    """Lazy-loading wrapper around Grounding DINO.

    The model is only loaded on the first call to detect() to keep startup fast.
    """

    def __init__(
        self,
        model_path: str = "models/gdino/gdino.pth",
        config_path: Optional[str] = None,
        device: Optional[str] = None,
        box_threshold: float = 0.3,
        text_threshold: float = 0.25,
    ) -> None:
        self._model_path  = model_path
        self._config_path = config_path or os.path.join(
            os.path.dirname(model_path), "GroundingDINO_SwinT_OGC.py"
        )
        self._device      = device or ("cuda" if self._cuda_available() else "cpu")
        self._box_thr     = box_threshold
        self._txt_thr     = text_threshold
        self._model: Any  = None
        self._loaded      = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def detect(
        self,
        image: Image.Image,
        prompt: str,
        box_threshold: Optional[float] = None,
        text_threshold: Optional[float] = None,
    ) -> list[Detection]:
        """Run text-guided detection and return a list of detections.

        Parameters
        ----------
        image : PIL.Image.Image
        prompt : dot-separated labels, e.g. "cat . dog . person"
        box_threshold : override instance box confidence threshold
        text_threshold : override token-level text threshold

        Returns
        -------
        list[Detection]  (sorted by score descending)
        """
        self._ensure_loaded()
        box_thr = box_threshold if box_threshold is not None else self._box_thr
        txt_thr = text_threshold if text_threshold is not None else self._txt_thr

        try:
            import torch  # noqa: PLC0415
            from groundingdino.util.inference import predict  # type: ignore[import]
            from groundingdino.util.utils import get_phrases_from_posmap  # type: ignore[import]
        except ImportError as exc:
            raise RuntimeError(
                "groundingdino n'est pas installé.\n"
                "pip install groundingdino-py"
            ) from exc

        w, h = image.size
        img_rgb = image.convert("RGB")

        # groundingdino predict() expects a tensor-transformed image
        import torchvision.transforms as T  # noqa: PLC0415
        transform = T.Compose([
            T.Resize([800], max_size=1333),
            T.ToTensor(),
            T.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ])
        img_t = transform(img_rgb).to(self._device)

        with torch.no_grad():
            boxes, logits, phrases = predict(
                model=self._model,
                image=img_t,
                caption=prompt.lower().strip(),
                box_threshold=box_thr,
                text_threshold=txt_thr,
                device=self._device,
            )

        detections: list[Detection] = []
        for box, logit, phrase in zip(boxes.tolist(), logits.tolist(), phrases):
            # boxes are normalised [cx, cy, w, h] — convert to xyxy pixels
            cx, cy, bw, bh = box
            x1 = (cx - bw / 2) * w
            y1 = (cy - bh / 2) * h
            x2 = (cx + bw / 2) * w
            y2 = (cy + bh / 2) * h
            detections.append({
                "bbox":  [x1, y1, x2, y2],
                "label": phrase,
                "score": float(logit),
            })

        detections.sort(key=lambda d: d["score"], reverse=True)
        logger.debug("GDINO detect: %d objects for prompt %r", len(detections), prompt)
        return detections

    def detect_multi(
        self,
        image: Image.Image,
        labels: list[str],
        **kwargs: Any,
    ) -> list[Detection]:
        """Convenience method — builds prompt from *labels* list automatically."""
        prompt = " . ".join(lbl.strip().lower() for lbl in labels if lbl.strip())
        return self.detect(image, prompt, **kwargs)

    # ------------------------------------------------------------------
    # Lazy loading
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if not _GDINO_AVAILABLE:
            raise RuntimeError(
                "torch n'est pas installé. Installez PyTorch d'abord."
            )
        if not os.path.isfile(self._model_path):
            raise RuntimeError(
                f"Modèle GDINO introuvable : {self._model_path}\n"
                "Téléchargez groundingdino_swint_ogc.pth dans models/gdino/"
            )
        if not os.path.isfile(self._config_path):
            raise RuntimeError(
                f"Config GDINO introuvable : {self._config_path}"
            )
        logger.info("Chargement Grounding DINO depuis %s…", self._model_path)
        try:
            from groundingdino.util.inference import load_model  # type: ignore[import]
            self._model = load_model(self._config_path, self._model_path,
                                     device=self._device)
            self._loaded = True
            logger.info("Grounding DINO chargé avec succès.")
        except Exception as exc:
            logger.exception("Échec du chargement Grounding DINO")
            raise RuntimeError(f"Impossible de charger Grounding DINO : {exc}") from exc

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
        return _GDINO_AVAILABLE and os.path.isfile(self._model_path)

    @property
    def is_loaded(self) -> bool:
        return self._loaded
