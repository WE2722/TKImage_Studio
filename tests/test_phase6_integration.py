"""Phase 6 functional integration test."""
import tempfile
from PIL import Image
import numpy as np
from src.core.annotation_manager import AnnotationManager
from src.core.export_engine import ExportEngine
from src.core.pipeline_data_model import Pipeline, PipelineStep, PipelineLibrary, STEP_QUALITY_CHECK
from src.core.pipeline_executor import PipelineExecutor

# --- ExportEngine all formats ---
a = AnnotationManager()
a.set_annotation("cat.jpg", description="cat", zone_coords=[10, 10, 60, 60])
a.set_annotation("dog.jpg", description="dog", zone_coords=[5, 5, 80, 90])
imgs = {
    "cat.jpg": Image.fromarray(np.random.randint(0, 255, (100, 100, 3), dtype=np.uint8)),
    "dog.jpg": Image.fromarray(np.random.randint(0, 255, (120, 80, 3), dtype=np.uint8)),
}
out = tempfile.mkdtemp()
eng = ExportEngine(a, imgs)
for fmt in ["coco", "yolo", "pascal_voc", "csv"]:
    r = eng.export(fmt, out)
    assert r.success, f"{fmt} failed: {r.errors}"
    print(f"  {fmt:12s}: n_img={r.n_images} n_ann={r.n_annotations}")
print("ExportEngine all formats OK")

# --- PipelineLibrary CRUD ---
lib_dir = tempfile.mkdtemp()
lib = PipelineLibrary(lib_dir)
p = Pipeline(name="Test Pipeline")
p.add_step(PipelineStep(
    step_type=STEP_QUALITY_CHECK,
    name="QC",
    params={"min_score": "30", "flag_on_fail": "true"},
))
lib.save(p)
loaded = lib.load(p.pipeline_id)
assert loaded.name == "Test Pipeline"
assert len(loaded.steps) == 1
all_p = lib.list_all()
assert len(all_p) == 1
print("PipelineLibrary CRUD OK")

# --- PipelineExecutor quality_check step ---
log = []

def on_progress(i, t, m):
    log.append(m)

def on_complete(ctx):
    log.append("DONE")

executor = PipelineExecutor(
    pipeline=loaded,
    images=imgs,
    annotator=a,
    on_progress=on_progress,
    on_complete=on_complete,
)
ctx = executor.run()
assert "DONE" in log
assert len(ctx["reports"]) == 2
print(f"PipelineExecutor quality_check OK; reports: {list(ctx['reports'].keys())}")

print()
print("=== Phase 6 functional validation PASSED ===")
