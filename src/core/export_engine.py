"""
export_engine.py — Multi-format dataset export for TkImage Studio.

Supported formats:
  1. COCO JSON       — MS-COCO instance format
  2. YOLO TXT        — YOLO darknet label files + images
  3. Pascal VOC XML  — VOC 2012 annotation XML
  4. CSV manifest    — flat CSV with filename, label, bbox, annotation fields
  5. HuggingFace Dataset  — saves data/ splits as HF datasets (datasets lib)
  6. TFRecord        — TensorFlow TFRecord (tensorflow required)

All export methods return an ExportResult dataclass.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PIL import Image

from src.core.annotation_manager import AnnotationManager
from src.core.split_manager import DatasetSplit
from src.utils.constants import EXPORT_DIR
from src.utils.helpers import get_project_root

logger = logging.getLogger(__name__)


@dataclass
class ExportResult:
    format_name: str
    output_path: str
    n_images: int
    n_annotations: int
    success: bool
    errors: list[str] = field(default_factory=list)


class ExportEngine:
    """All-in-one export hub for annotated datasets.

    Parameters
    ----------
    annotator : AnnotationManager
    images : dict {filename: PIL.Image.Image}
    label_map : dict {filename: class_label}
    split : optional DatasetSplit (used by HF / YOLO split-aware exports)
    """

    def __init__(
        self,
        annotator: AnnotationManager,
        images: Optional[dict[str, Image.Image]] = None,
        label_map: Optional[dict[str, str]] = None,
        split: Optional[DatasetSplit] = None,
    ) -> None:
        self._annotator  = annotator
        self._images     = images or {}
        self._label_map  = label_map or {}
        self._split      = split
        self._root       = get_project_root()

    # ------------------------------------------------------------------
    # Dispatch
    # ------------------------------------------------------------------

    def export(
        self,
        fmt: str,
        output_dir: str,
        progress_cb: Optional[callable] = None,
    ) -> ExportResult:
        """Route to the correct export method by *fmt* name."""
        fmt = fmt.lower().strip()
        method_map = {
            "coco":         self.export_coco,
            "yolo":         self.export_yolo,
            "pascal_voc":   self.export_pascal_voc,
            "voc":          self.export_pascal_voc,
            "csv":          self.export_csv,
            "huggingface":  self.export_huggingface,
            "hf":           self.export_huggingface,
            "tfrecord":     self.export_tfrecord,
        }
        fn = method_map.get(fmt)
        if fn is None:
            return ExportResult(
                format_name=fmt, output_path=output_dir,
                n_images=0, n_annotations=0, success=False,
                errors=[f"Format inconnu : {fmt}"],
            )
        os.makedirs(output_dir, exist_ok=True)
        return fn(output_dir, progress_cb=progress_cb)

    # ------------------------------------------------------------------
    # 1. COCO JSON
    # ------------------------------------------------------------------

    def export_coco(
        self,
        output_dir: str,
        progress_cb: Optional[callable] = None,
    ) -> ExportResult:
        errors: list[str] = []
        all_ann = self._annotator.all_annotations()
        classes = sorted(set(self._label_map.values())) if self._label_map else []
        cat_id  = {c: i + 1 for i, c in enumerate(classes)}

        images_list: list[dict] = []
        annotations_list: list[dict] = []
        ann_id = 1

        filenames = list(self._images.keys()) or list(all_ann.keys())
        n = len(filenames)

        for img_id, fname in enumerate(filenames, start=1):
            img = self._images.get(fname)
            w, h = (img.size if img else (0, 0))
            images_list.append({
                "id": img_id, "file_name": fname,
                "width": w, "height": h,
            })
            ann = all_ann.get(fname, {})
            zc = ann.get("zone_coords")
            label = self._label_map.get(fname, "unknown")
            cid = cat_id.get(label, 0)
            if zc:
                bbox_coco = self._to_coco_bbox(zc, w, h)
                annotations_list.append({
                    "id": ann_id, "image_id": img_id,
                    "category_id": cid,
                    "bbox": bbox_coco,
                    "area": bbox_coco[2] * bbox_coco[3],
                    "iscrowd": 0,
                    "segmentation": [],
                })
                ann_id += 1
            if progress_cb and n:
                progress_cb(img_id / n)

        coco = {
            "info": {"description": "TkImage Studio Export", "version": "1.0"},
            "licenses": [],
            "images": images_list,
            "annotations": annotations_list,
            "categories": [{"id": v, "name": k} for k, v in cat_id.items()],
        }
        out_path = os.path.join(output_dir, "annotations_coco.json")
        try:
            with open(out_path, "w", encoding="utf-8") as fh:
                json.dump(coco, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            errors.append(str(exc))

        return ExportResult("COCO", out_path, len(images_list),
                            len(annotations_list), not errors, errors)

    # ------------------------------------------------------------------
    # 2. YOLO TXT
    # ------------------------------------------------------------------

    def export_yolo(
        self,
        output_dir: str,
        progress_cb: Optional[callable] = None,
    ) -> ExportResult:
        errors: list[str] = []
        all_ann = self._annotator.all_annotations()
        classes = sorted(set(self._label_map.values())) if self._label_map else []
        cls_idx = {c: i for i, c in enumerate(classes)}

        labels_dir = os.path.join(output_dir, "labels")
        images_dir = os.path.join(output_dir, "images")
        os.makedirs(labels_dir, exist_ok=True)
        os.makedirs(images_dir, exist_ok=True)

        n_ann = 0
        filenames = list(self._images.keys()) or list(all_ann.keys())
        n = len(filenames)

        for i, fname in enumerate(filenames):
            img = self._images.get(fname)
            w, h = (img.size if img else (1, 1))
            ann = all_ann.get(fname, {})
            zc  = ann.get("zone_coords")
            label = self._label_map.get(fname, "unknown")
            cidx  = cls_idx.get(label, 0)

            stem = Path(fname).stem
            txt_path = os.path.join(labels_dir, f"{stem}.txt")
            if zc:
                yolo_line = self._to_yolo_line(cidx, zc, w, h)
                try:
                    with open(txt_path, "w", encoding="utf-8") as fh:
                        fh.write(yolo_line + "\n")
                    n_ann += 1
                except OSError as exc:
                    errors.append(str(exc))

            if img:
                try:
                    img_out = os.path.join(images_dir, fname)
                    os.makedirs(os.path.dirname(img_out), exist_ok=True)
                    img.save(img_out)
                except (OSError, Exception) as exc:
                    errors.append(f"{fname}: {exc}")

            if progress_cb and n:
                progress_cb((i + 1) / n)

        # Write classes.txt
        classes_path = os.path.join(output_dir, "classes.txt")
        try:
            with open(classes_path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(classes))
        except OSError as exc:
            errors.append(str(exc))

        return ExportResult("YOLO", output_dir, len(filenames), n_ann,
                            not errors, errors)

    # ------------------------------------------------------------------
    # 3. Pascal VOC XML
    # ------------------------------------------------------------------

    def export_pascal_voc(
        self,
        output_dir: str,
        progress_cb: Optional[callable] = None,
    ) -> ExportResult:
        errors: list[str] = []
        all_ann = self._annotator.all_annotations()
        ann_dir = os.path.join(output_dir, "Annotations")
        os.makedirs(ann_dir, exist_ok=True)

        filenames = list(self._images.keys()) or list(all_ann.keys())
        n = len(filenames)
        n_ann = 0

        for i, fname in enumerate(filenames):
            img = self._images.get(fname)
            w, h = (img.size if img else (0, 0))
            ann  = all_ann.get(fname, {})
            label = self._label_map.get(fname, "unknown")
            zc    = ann.get("zone_coords")

            root = ET.Element("annotation")
            ET.SubElement(root, "filename").text = fname
            size_el = ET.SubElement(root, "size")
            ET.SubElement(size_el, "width").text  = str(w)
            ET.SubElement(size_el, "height").text = str(h)
            ET.SubElement(size_el, "depth").text  = "3"

            if zc:
                obj = ET.SubElement(root, "object")
                ET.SubElement(obj, "name").text = label
                ET.SubElement(obj, "difficult").text = "0"
                bnd = ET.SubElement(obj, "bndbox")
                box = zc if len(zc) == 4 and all(isinstance(v, (int, float)) for v in zc) \
                       else [0, 0, w, h]
                ET.SubElement(bnd, "xmin").text = str(int(box[0]))
                ET.SubElement(bnd, "ymin").text = str(int(box[1]))
                ET.SubElement(bnd, "xmax").text = str(int(box[2]))
                ET.SubElement(bnd, "ymax").text = str(int(box[3]))
                n_ann += 1

            stem = Path(fname).stem
            xml_path = os.path.join(ann_dir, f"{stem}.xml")
            try:
                tree = ET.ElementTree(root)
                ET.indent(tree)
                tree.write(xml_path, encoding="utf-8", xml_declaration=True)
            except OSError as exc:
                errors.append(str(exc))

            if progress_cb and n:
                progress_cb((i + 1) / n)

        return ExportResult("Pascal VOC", ann_dir, len(filenames), n_ann,
                            not errors, errors)

    # ------------------------------------------------------------------
    # 4. CSV manifest
    # ------------------------------------------------------------------

    def export_csv(
        self,
        output_dir: str,
        progress_cb: Optional[callable] = None,
    ) -> ExportResult:
        errors: list[str] = []
        all_ann = self._annotator.all_annotations()
        filenames = list(self._images.keys()) or list(all_ann.keys())
        out_path = os.path.join(output_dir, "dataset.csv")

        rows = []
        n = len(filenames)
        for i, fname in enumerate(filenames):
            ann   = all_ann.get(fname, {})
            label = self._label_map.get(fname, "")
            zc    = ann.get("zone_coords", "")
            rows.append({
                "filename":    fname,
                "label":       label,
                "description": ann.get("description", ""),
                "tags":        "|".join(ann.get("tags", [])),
                "zone_coords": str(zc) if zc else "",
                "status":      ann.get("status", ""),
                "confidence":  str(ann.get("confidence", "")),
                "source":      ann.get("source", ""),
            })
            if progress_cb and n:
                progress_cb((i + 1) / n)

        try:
            with open(out_path, "w", newline="", encoding="utf-8") as fh:
                if rows:
                    writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                    writer.writeheader()
                    writer.writerows(rows)
        except OSError as exc:
            errors.append(str(exc))

        return ExportResult("CSV", out_path, len(filenames), len(rows),
                            not errors, errors)

    # ------------------------------------------------------------------
    # 5. HuggingFace Dataset
    # ------------------------------------------------------------------

    def export_huggingface(
        self,
        output_dir: str,
        progress_cb: Optional[callable] = None,
    ) -> ExportResult:
        try:
            from datasets import Dataset, DatasetDict  # type: ignore[import]
        except ImportError:
            return ExportResult(
                "HuggingFace", output_dir, 0, 0, False,
                ["datasets non installé — pip install datasets"],
            )

        all_ann = self._annotator.all_annotations()
        filenames = list(self._images.keys()) or list(all_ann.keys())
        n = len(filenames)

        def _make_rows(fns: list[str]) -> list[dict]:
            rows = []
            for fn in fns:
                ann = all_ann.get(fn, {})
                rows.append({
                    "image_path":  fn,
                    "label":       self._label_map.get(fn, ""),
                    "description": ann.get("description", ""),
                    "tags":        ann.get("tags", []),
                    "zone_coords": ann.get("zone_coords") or [],
                    "status":      ann.get("status", ""),
                })
            return rows

        if self._split:
            datasets = DatasetDict({
                "train": Dataset.from_list(_make_rows(self._split.train)),
                "val":   Dataset.from_list(_make_rows(self._split.val)),
                "test":  Dataset.from_list(_make_rows(self._split.test)),
            })
        else:
            datasets = Dataset.from_list(_make_rows(filenames))

        try:
            datasets.save_to_disk(output_dir)
            if progress_cb:
                progress_cb(1.0)
        except Exception as exc:
            return ExportResult("HuggingFace", output_dir, n, n, False, [str(exc)])

        return ExportResult("HuggingFace", output_dir, n, n, True)

    # ------------------------------------------------------------------
    # 6. TFRecord
    # ------------------------------------------------------------------

    def export_tfrecord(
        self,
        output_dir: str,
        progress_cb: Optional[callable] = None,
    ) -> ExportResult:
        try:
            import tensorflow as tf  # type: ignore[import]
        except ImportError:
            return ExportResult(
                "TFRecord", output_dir, 0, 0, False,
                ["tensorflow non installé — pip install tensorflow"],
            )

        import io  # noqa: PLC0415

        all_ann = self._annotator.all_annotations()
        filenames = list(self._images.keys()) or list(all_ann.keys())
        out_path = os.path.join(output_dir, "dataset.tfrecord")
        n = len(filenames)
        n_written = 0
        errors: list[str] = []

        with tf.io.TFRecordWriter(out_path) as writer:
            for i, fname in enumerate(filenames):
                try:
                    img = self._images.get(fname)
                    ann = all_ann.get(fname, {})
                    label = self._label_map.get(fname, "")
                    buf = io.BytesIO()
                    if img:
                        img.convert("RGB").save(buf, format="JPEG")
                    img_bytes = buf.getvalue()
                    feature = {
                        "image/filename": tf.train.Feature(bytes_list=tf.train.BytesList(
                            value=[fname.encode("utf-8")])),
                        "image/encoded":  tf.train.Feature(bytes_list=tf.train.BytesList(
                            value=[img_bytes])),
                        "image/label":    tf.train.Feature(bytes_list=tf.train.BytesList(
                            value=[label.encode("utf-8")])),
                    }
                    zc = ann.get("zone_coords")
                    if zc and len(zc) == 4:
                        feature["bbox/xmin"] = tf.train.Feature(
                            float_list=tf.train.FloatList(value=[zc[0]]))
                        feature["bbox/ymin"] = tf.train.Feature(
                            float_list=tf.train.FloatList(value=[zc[1]]))
                        feature["bbox/xmax"] = tf.train.Feature(
                            float_list=tf.train.FloatList(value=[zc[2]]))
                        feature["bbox/ymax"] = tf.train.Feature(
                            float_list=tf.train.FloatList(value=[zc[3]]))
                    example = tf.train.Example(
                        features=tf.train.Features(feature=feature))
                    writer.write(example.SerializeToString())
                    n_written += 1
                except Exception as exc:
                    errors.append(f"{fname}: {exc}")
                if progress_cb and n:
                    progress_cb((i + 1) / n)

        return ExportResult("TFRecord", out_path, n, n_written, not errors, errors)

    # ------------------------------------------------------------------
    # Coordinate helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _to_coco_bbox(
        coords: list, w: int, h: int
    ) -> list[float]:
        """Convert [x1,y1,x2,y2] or polygon to COCO [x,y,width,height]."""
        if len(coords) == 4 and all(isinstance(v, (int, float)) for v in coords):
            x1, y1, x2, y2 = coords
            return [float(x1), float(y1), float(x2 - x1), float(y2 - y1)]
        # Polygon: compute bounding box
        xs = [p[0] for p in coords]
        ys = [p[1] for p in coords]
        x1, x2 = min(xs), max(xs)
        y1, y2 = min(ys), max(ys)
        return [float(x1), float(y1), float(x2 - x1), float(y2 - y1)]

    @staticmethod
    def _to_yolo_line(
        class_idx: int, coords: list, w: int, h: int
    ) -> str:
        """Return a YOLO label line: <class> <cx> <cy> <bw> <bh> (normalised)."""
        if w == 0 or h == 0:
            return f"{class_idx} 0.5 0.5 1.0 1.0"
        if len(coords) == 4 and all(isinstance(v, (int, float)) for v in coords):
            x1, y1, x2, y2 = coords
        else:
            xs = [p[0] for p in coords]
            ys = [p[1] for p in coords]
            x1, x2 = min(xs), max(xs)
            y1, y2 = min(ys), max(ys)
        cx = ((x1 + x2) / 2) / w
        cy = ((y1 + y2) / 2) / h
        bw = (x2 - x1) / w
        bh = (y2 - y1) / h
        return f"{class_idx} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}"
