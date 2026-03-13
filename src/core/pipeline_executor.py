"""
pipeline_executor.py — Executes a Pipeline against a set of images.

Runs each enabled PipelineStep in sequence via the TaskQueue, emitting
progress events to an optional callback. All heavy work runs on a
background thread; GUI updates must be posted via root.after().

Supported step types
--------------------
filter          : apply a named PIL/image-processing filter
sam_segment     : run SAMEngine.predict_from_box on annotated images
gdino_detect    : run GDINOEngine.detect on each image
optical_flow    : interpolate annotations between key frames
quality_check   : run QualityAnalyzer and flag low-quality images
export          : run ExportEngine.dispatch with params["format"]
custom          : call params["callable"](image, fname, context) → image

Context dict passed between steps
----------------------------------
{
    "images":     dict[str, PIL.Image] — current state (mutated per step),
    "annotator":  AnnotationManager,
    "reports":    dict[str, QualityReport] — filled by quality_check step,
    "detections": dict[str, list[dict]]    — filled by gdino_detect step,
    "log":        list[str]                — human-readable step messages,
}
"""

from __future__ import annotations

import logging
import os
from typing import Callable

from src.core.pipeline_data_model import (
    Pipeline,
    PipelineStep,
    STEP_FILTER,
    STEP_SAM_SEGMENT,
    STEP_GDINO_DETECT,
    STEP_OPTICAL_FLOW,
    STEP_QUALITY_CHECK,
    STEP_EXPORT,
    STEP_CUSTOM,
)
from src.core.annotation_manager import AnnotationManager

logger = logging.getLogger(__name__)

# Progress callback signature: (step_index: int, total: int, message: str) -> None
ProgressCallback = Callable[[int, int, str], None]


class PipelineExecutor:
    """Executes a Pipeline against a set of in-memory images.

    Parameters
    ----------
    pipeline  : the Pipeline to run.
    images    : mapping from filename → PIL.Image (mutated by filter steps).
    annotator : AnnotationManager holding current annotations.
    on_progress : optional callback invoked after each step completes.
    on_complete : optional callback invoked when the full run finishes.
                  Receives the final context dict.
    on_error    : optional callback invoked when an unrecoverable error
                  occurs.  Receives (step, exc).
    """

    def __init__(
        self,
        pipeline:    Pipeline,
        images:      dict,
        annotator:   AnnotationManager,
        on_progress: ProgressCallback | None = None,
        on_complete: Callable[[dict], None] | None = None,
        on_error:    Callable[[PipelineStep | None, Exception], None] | None = None,
    ) -> None:
        self._pipeline    = pipeline
        self._on_progress = on_progress or (lambda *a: None)
        self._on_complete = on_complete or (lambda ctx: None)
        self._on_error    = on_error    or (lambda s, e: None)

        self._context: dict = {
            "images":     dict(images),
            "annotator":  annotator,
            "reports":    {},
            "detections": {},
            "log":        [],
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self) -> dict:
        """Execute all enabled steps synchronously; return final context.

        Intended to be called from a background thread (e.g. TaskQueue).
        """
        steps = self._pipeline.enabled_steps()
        total = len(steps)
        self._log(f"=== Pipeline '{self._pipeline.name}' — {total} étape(s) ===")

        for idx, step in enumerate(steps):
            self._on_progress(idx, total, f"Étape {idx + 1}/{total} : {step.name}")
            try:
                self._run_step(step)
                self._log(f"[OK] {step.name}")
            except Exception as exc:  # noqa: BLE001
                self._log(f"[ERREUR] {step.name} : {exc}")
                logger.exception("Pipeline step '%s' failed", step.name)
                self._on_error(step, exc)
                # Non-fatal by default: continue to next step
                # A future 'stop_on_error' param could abort here

        self._on_progress(total, total, "Pipeline terminé.")
        self._log("=== Pipeline terminé ===")
        self._on_complete(self._context)
        return self._context

    # ------------------------------------------------------------------
    # Step dispatchers
    # ------------------------------------------------------------------

    def _run_step(self, step: PipelineStep) -> None:
        dispatch = {
            STEP_FILTER:        self._step_filter,
            STEP_SAM_SEGMENT:   self._step_sam_segment,
            STEP_GDINO_DETECT:  self._step_gdino_detect,
            STEP_OPTICAL_FLOW:  self._step_optical_flow,
            STEP_QUALITY_CHECK: self._step_quality_check,
            STEP_EXPORT:        self._step_export,
            STEP_CUSTOM:        self._step_custom,
        }
        handler = dispatch.get(step.step_type)
        if handler is None:
            raise ValueError(f"Type d'étape inconnu : {step.step_type!r}")
        handler(step)

    # ── filter ──────────────────────────────────────────────────────

    def _step_filter(self, step: PipelineStep) -> None:
        """Apply a named PIL filter to every image in context.

        params["filter_name"] : one of the ip.apply_* function names.
        params["filter_kwargs"] : optional dict of extra kwargs.
        """
        import src.core.image_processing as ip

        filter_name   = step.params.get("filter_name", "apply_grayscale")
        filter_kwargs = step.params.get("filter_kwargs", {})
        fn = getattr(ip, filter_name, None)
        if fn is None:
            raise ValueError(f"Filtre introuvable : {filter_name!r}")

        images = self._context["images"]
        for fname, img in list(images.items()):
            images[fname] = fn(img, **filter_kwargs)

    # ── sam_segment ─────────────────────────────────────────────────

    def _step_sam_segment(self, step: PipelineStep) -> None:
        """Run SAM segmentation on images that already have bbox annotations.

        params["model_path"] : optional path to SAM checkpoint.
        params["source_tag"] : annotation source tag (default "sam_pipeline").
        """
        from src.core.sam_engine import SAMEngine
        from src.core.annotation_manager import SOURCE_SAM

        model_path = step.params.get("model_path", "")
        source_tag = step.params.get("source_tag", "sam_pipeline")
        engine     = SAMEngine(model_path or None)

        annotator: AnnotationManager = self._context["annotator"]
        images = self._context["images"]

        for fname, img in images.items():
            ann = annotator.get_annotation(fname)
            if ann is None:
                continue
            coords = ann.get("zone_coords")
            if coords is None or len(coords) != 4:
                continue
            try:
                mask = engine.predict_from_box(img, coords)
                polygon = engine.mask_to_polygon(mask)
                annotator.set_annotation(
                    fname,
                    zone_coords=polygon,
                    source=SOURCE_SAM,
                    confidence=float(step.params.get("confidence", 0.9)),
                )
            except Exception as exc:  # noqa: BLE001
                self._log(f"  SAM skipped {fname}: {exc}")

    # ── gdino_detect ────────────────────────────────────────────────

    def _step_gdino_detect(self, step: PipelineStep) -> None:
        """Run GroundingDINO text-prompt detection on all images.

        params["prompt"]     : text prompt (required).
        params["box_threshold"] : float, default 0.3.
        params["text_threshold"] : float, default 0.25.
        """
        from src.core.gdino_engine import GDINOEngine
        from src.core.annotation_manager import SOURCE_GDINO

        prompt = step.params.get("prompt", "")
        if not prompt:
            raise ValueError("Le paramètre 'prompt' est requis pour gdino_detect.")

        engine = GDINOEngine(
            box_threshold  = float(step.params.get("box_threshold",  0.3)),
            text_threshold = float(step.params.get("text_threshold", 0.25)),
        )
        annotator: AnnotationManager = self._context["annotator"]
        detections_store = self._context["detections"]
        images = self._context["images"]

        for fname, img in images.items():
            try:
                dets = engine.detect(img, prompt)
                detections_store[fname] = dets
                if dets:
                    best = max(dets, key=lambda d: d.get("score", 0))
                    annotator.set_annotation(
                        fname,
                        description   = best.get("label", prompt),
                        zone_coords   = best["bbox"],
                        source        = SOURCE_GDINO,
                        confidence    = float(best.get("score", 0.0)),
                    )
            except Exception as exc:  # noqa: BLE001
                self._log(f"  GDINO skipped {fname}: {exc}")

    # ── optical_flow ────────────────────────────────────────────────

    def _step_optical_flow(self, step: PipelineStep) -> None:
        """Interpolate annotations between consecutive key frames.

        params["key_indices"] : list of int indices into sorted image list
                                that are treated as key frames.
                                If absent, uses first and last frames.
        """
        from src.core.optical_flow import OpticalFlowInterpolator
        import numpy as np

        annotator: AnnotationManager = self._context["annotator"]
        images = self._context["images"]
        fnames = sorted(images.keys())

        if len(fnames) < 2:
            self._log("  optical_flow: moins de 2 images, étape ignorée.")
            return

        key_indices: list[int] = step.params.get("key_indices", [0, len(fnames) - 1])
        key_indices = sorted(set(key_indices))

        interp = OpticalFlowInterpolator()

        # Build key_annotations dict  {index: list_of_coords}
        key_annotations: dict[int, list] = {}
        for ki in key_indices:
            if ki < len(fnames):
                ann = annotator.get_annotation(fnames[ki])
                coords = ann.get("zone_coords") if ann else None
                if coords:
                    key_annotations[ki] = coords

        if len(key_annotations) < 2:
            self._log("  optical_flow: pas assez d'annotations-clé, étape ignorée.")
            return

        # Convert PIL images to numpy arrays for optical flow
        np_images = {}
        for fname, pil_img in images.items():
            np_images[fname] = np.array(pil_img.convert("RGB"))

        frames_list = [np_images[f] for f in fnames]
        all_coords = interp.interpolate_sequence(frames_list, key_annotations, key_indices)

        from src.core.annotation_manager import SOURCE_INTERPOLATED
        for idx, coords in all_coords.items():
            if idx < len(fnames) and idx not in key_annotations:
                annotator.set_annotation(
                    fnames[idx],
                    zone_coords = coords,
                    source      = SOURCE_INTERPOLATED,
                    confidence  = 0.7,
                )

    # ── quality_check ────────────────────────────────────────────────

    def _step_quality_check(self, step: PipelineStep) -> None:
        """Run QualityAnalyzer on all images. Flag low-quality ones.

        params["min_score"]      : float threshold 0-100, default 40.
        params["flag_on_fail"]   : bool, whether to flag annotation, default True.
        """
        from src.core.quality_analyzer import QualityAnalyzer

        min_score   = float(step.params.get("min_score",   40.0))
        flag_on_fail = bool(step.params.get("flag_on_fail", True))
        annotator: AnnotationManager = self._context["annotator"]
        images    = self._context["images"]
        reports   = self._context["reports"]

        for fname, pil_img in images.items():
            report = QualityAnalyzer.analyze(pil_img)
            reports[fname] = report
            if report.composite_score < min_score and flag_on_fail:
                from src.core.annotation_manager import STATUS_NEEDS_EDIT
                ann = annotator.get_annotation(fname) or {}
                issues_str = "; ".join(report.issues)
                annotator.set_annotation(
                    fname,
                    description = ann.get("description", ""),
                    status      = STATUS_NEEDS_EDIT,
                    tags        = ann.get("tags", []) + ["low_quality"],
                )
                self._log(f"  Qualite faible: {fname} (score={report.composite_score:.1f}) -- {issues_str}")

    # ── export ───────────────────────────────────────────────────────

    def _step_export(self, step: PipelineStep) -> None:
        """Export the dataset using ExportEngine.

        params["format"]      : export format key (default "yolo").
        params["output_dir"]  : destination directory (required).
        """
        from src.core.export_engine import ExportEngine

        fmt        = step.params.get("format", "yolo")
        output_dir = step.params.get("output_dir", "")
        if not output_dir:
            raise ValueError("Le paramètre 'output_dir' est requis pour l'étape export.")

        annotator: AnnotationManager = self._context["annotator"]
        images = self._context["images"]
        engine = ExportEngine(annotator, images)
        result = engine.export(fmt, output_dir)
        if not result.success:
            raise RuntimeError(f"Export {fmt} échoué : " + "; ".join(result.errors))
        self._log(f"  Export {fmt}: {result.n_images} images, {result.n_annotations} annotations → {output_dir}")

    # ── custom ───────────────────────────────────────────────────────

    def _step_custom(self, step: PipelineStep) -> None:
        """Call a user-supplied callable stored in params["callable"].

        The callable signature must be:
            fn(images: dict, annotator: AnnotationManager, params: dict, log: list) -> None
        """
        fn = step.params.get("callable")
        if not callable(fn):
            raise ValueError("params['callable'] doit être une fonction appelable.")
        fn(
            self._context["images"],
            self._context["annotator"],
            step.params,
            self._context["log"],
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _log(self, msg: str) -> None:
        self._context["log"].append(msg)
        logger.info(msg)
