"""
clip_engine.py — CLIP-based semantic similarity engine for TkImage Studio.

Provides:
  • encode_image(pil_image) → 512-dim float32 embedding
  • encode_text(text) → 512-dim float32 embedding
  • similarity(vec_a, vec_b) → float [-1, 1]
  • rank_images(query_text, images) → sorted list of (filename, score)
  • find_similar(query_image, candidates) → sorted list of (filename, score)

Gracefully degrades if clip / torch are not installed.

Usage:
    engine = CLIPEngine(model_name="ViT-B/32")
    results = engine.rank_images("a cat on a roof", {"cat.jpg": img1, "dog.jpg": img2})
"""

from __future__ import annotations

import logging
import os
from typing import Any, Optional, Union

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

_CLIP_AVAILABLE = False
try:
    import torch  # noqa: F401
    _CLIP_AVAILABLE = True
except ImportError:
    pass


class CLIPEngine:
    """Lazy-loading CLIP image + text encoder.

    The model is only loaded on the first encode call.
    """

    def __init__(
        self,
        model_name: str = "ViT-B/32",
        device: Optional[str] = None,
    ) -> None:
        self._model_name = model_name
        self._device     = device or ("cuda" if self._cuda_available() else "cpu")
        self._model: Any  = None
        self._preprocess: Any = None
        self._loaded      = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def encode_image(self, image: Image.Image) -> np.ndarray:
        """Return a normalised CLIP image embedding (shape: [D])."""
        self._ensure_loaded()
        import torch  # noqa: PLC0415
        img_t = self._preprocess(image.convert("RGB")).unsqueeze(0).to(self._device)
        with torch.no_grad():
            feat = self._model.encode_image(img_t)
        feat = feat / feat.norm(dim=-1, keepdim=True)
        return feat.squeeze(0).cpu().numpy().astype(np.float32)

    def encode_text(self, text: str) -> np.ndarray:
        """Return a normalised CLIP text embedding (shape: [D])."""
        self._ensure_loaded()
        import clip   # type: ignore[import]  # noqa: PLC0415
        import torch  # noqa: PLC0415
        tokens = clip.tokenize([text]).to(self._device)
        with torch.no_grad():
            feat = self._model.encode_text(tokens)
        feat = feat / feat.norm(dim=-1, keepdim=True)
        return feat.squeeze(0).cpu().numpy().astype(np.float32)

    @staticmethod
    def similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
        """Cosine similarity between two L2-normalised vectors."""
        return float(np.dot(vec_a, vec_b))

    def rank_images(
        self,
        query_text: str,
        images: dict[str, Image.Image],
        progress_cb: Optional[callable] = None,
    ) -> list[tuple[str, float]]:
        """Rank *images* by CLIP similarity to *query_text*.

        Returns
        -------
        list[(filename, score)] sorted by score descending
        """
        if not images:
            return []
        text_vec = self.encode_text(query_text)
        results: list[tuple[str, float]] = []
        n = len(images)
        for i, (fname, img) in enumerate(images.items()):
            try:
                img_vec = self.encode_image(img)
                score = self.similarity(text_vec, img_vec)
                results.append((fname, score))
            except Exception as exc:
                logger.warning("CLIP encode failed for %s: %s", fname, exc)
            if progress_cb and n > 0:
                progress_cb((i + 1) / n)
        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def find_similar(
        self,
        query_image: Image.Image,
        candidates: dict[str, Image.Image],
        top_k: Optional[int] = None,
    ) -> list[tuple[str, float]]:
        """Find images in *candidates* most similar to *query_image*.

        Returns
        -------
        list[(filename, score)] sorted by score descending
        """
        if not candidates:
            return []
        query_vec = self.encode_image(query_image)
        results: list[tuple[str, float]] = []
        for fname, img in candidates.items():
            try:
                vec = self.encode_image(img)
                results.append((fname, self.similarity(query_vec, vec)))
            except Exception as exc:
                logger.warning("CLIP similarity failed for %s: %s", fname, exc)
        results.sort(key=lambda x: x[1], reverse=True)
        if top_k is not None:
            return results[:top_k]
        return results

    def find_duplicates(
        self,
        images: dict[str, Image.Image],
        threshold: float = 0.97,
    ) -> list[tuple[str, str, float]]:
        """Find near-duplicate image pairs above *threshold* similarity.

        Returns
        -------
        list[(filename_a, filename_b, score)] sorted by score descending
        """
        filenames = list(images.keys())
        vecs = {fn: self.encode_image(img) for fn, img in images.items()}
        pairs: list[tuple[str, str, float]] = []
        for i in range(len(filenames)):
            for j in range(i + 1, len(filenames)):
                score = self.similarity(vecs[filenames[i]], vecs[filenames[j]])
                if score >= threshold:
                    pairs.append((filenames[i], filenames[j], score))
        pairs.sort(key=lambda x: x[2], reverse=True)
        return pairs

    # ------------------------------------------------------------------
    # Lazy loading
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        if not _CLIP_AVAILABLE:
            raise RuntimeError(
                "CLIP n'est pas installé. Installez : pip install openai-clip"
            )
        logger.info("Chargement CLIP %s (device=%s)…", self._model_name, self._device)
        try:
            import clip   # type: ignore[import]  # noqa: PLC0415
            self._model, self._preprocess = clip.load(
                self._model_name, device=self._device
            )
            self._model.eval()
            self._loaded = True
            logger.info("CLIP %s chargé avec succès.", self._model_name)
        except Exception as exc:
            logger.exception("Échec du chargement CLIP")
            raise RuntimeError(f"Impossible de charger CLIP : {exc}") from exc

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
        return _CLIP_AVAILABLE

    @property
    def is_loaded(self) -> bool:
        return self._loaded
