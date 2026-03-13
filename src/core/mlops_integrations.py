"""
mlops_integrations.py — HuggingFace Hub, DVC, and MLflow integration helpers.

Each integration class is self-contained and gracefully degraded when the
underlying library is not installed.

Usage examples:

    HFHubIntegration.push_dataset("my-org/my-dataset", "./data/exports/hf")
    DVCIntegration.add_and_push(["data/exports/"], remote="myremote")
    MLflowIntegration(tracking_uri="http://localhost:5000").log_run(metrics, params)
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ===========================================================================
# HuggingFace Hub
# ===========================================================================

class HFHubIntegration:
    """Push datasets and model cards to HuggingFace Hub."""

    @staticmethod
    def is_available() -> bool:
        try:
            import huggingface_hub  # noqa: F401
            return True
        except ImportError:
            return False

    @staticmethod
    def push_dataset(
        repo_id: str,
        data_dir: str,
        token: Optional[str] = None,
        commit_message: str = "Upload via TkImage Studio",
        private: bool = False,
    ) -> bool:
        """Push a local HF dataset directory to the Hub.

        Parameters
        ----------
        repo_id : e.g. "my-org/my-dataset"
        data_dir : path produced by ExportEngine.export_huggingface()
        token : HF write token (or set HF_TOKEN env var)
        private : create a private repo

        Returns True on success.
        """
        if not HFHubIntegration.is_available():
            logger.error("huggingface_hub non installé — pip install huggingface-hub")
            return False
        try:
            from huggingface_hub import HfApi  # type: ignore[import]
            api = HfApi(token=token or os.environ.get("HF_TOKEN", ""))
            api.create_repo(repo_id, repo_type="dataset",
                            private=private, exist_ok=True)
            api.upload_folder(
                folder_path=data_dir,
                repo_id=repo_id,
                repo_type="dataset",
                commit_message=commit_message,
            )
            logger.info("Dataset poussé sur HuggingFace Hub : %s", repo_id)
            return True
        except Exception as exc:
            logger.error("HF Hub push failed: %s", exc)
            return False

    @staticmethod
    def push_model_card(
        repo_id: str,
        card_content: str,
        token: Optional[str] = None,
    ) -> bool:
        """Create or update a model card README.md on HF Hub."""
        if not HFHubIntegration.is_available():
            return False
        try:
            from huggingface_hub import HfApi  # type: ignore[import]
            import tempfile, os  # noqa: PLC0415
            api = HfApi(token=token or os.environ.get("HF_TOKEN", ""))
            with tempfile.NamedTemporaryFile(mode="w", suffix=".md",
                                             delete=False, encoding="utf-8") as tmp:
                tmp.write(card_content)
                tmp_path = tmp.name
            api.upload_file(
                path_or_fileobj=tmp_path,
                path_in_repo="README.md",
                repo_id=repo_id,
                repo_type="dataset",
            )
            os.unlink(tmp_path)
            return True
        except Exception as exc:
            logger.error("HF model card push failed: %s", exc)
            return False


# ===========================================================================
# DVC
# ===========================================================================

class DVCIntegration:
    """Run DVC commands to version-control datasets."""

    @staticmethod
    def is_available() -> bool:
        """Return True if dvc CLI is on PATH."""
        try:
            result = subprocess.run(
                ["dvc", "--version"],
                capture_output=True, text=True, timeout=5,
            )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    @staticmethod
    def init(cwd: Optional[str] = None) -> bool:
        """Run `dvc init` in the given directory."""
        return DVCIntegration._run(["dvc", "init"], cwd) == 0

    @staticmethod
    def add(paths: list[str], cwd: Optional[str] = None) -> bool:
        """Run `dvc add <paths...>` to track files with DVC."""
        return DVCIntegration._run(["dvc", "add"] + paths, cwd) == 0

    @staticmethod
    def push(remote: Optional[str] = None, cwd: Optional[str] = None) -> bool:
        """Run `dvc push` (optionally to a named remote)."""
        cmd = ["dvc", "push"]
        if remote:
            cmd += ["-r", remote]
        return DVCIntegration._run(cmd, cwd) == 0

    @staticmethod
    def pull(remote: Optional[str] = None, cwd: Optional[str] = None) -> bool:
        """Run `dvc pull`."""
        cmd = ["dvc", "pull"]
        if remote:
            cmd += ["-r", remote]
        return DVCIntegration._run(cmd, cwd) == 0

    @staticmethod
    def add_and_push(
        paths: list[str],
        remote: Optional[str] = None,
        cwd: Optional[str] = None,
    ) -> bool:
        """Convenience: dvc add + git add .dvc + dvc push."""
        if not DVCIntegration.is_available():
            logger.error("DVC non installé — pip install dvc")
            return False
        ok = DVCIntegration.add(paths, cwd)
        if not ok:
            return False
        return DVCIntegration.push(remote, cwd)

    @staticmethod
    def _run(cmd: list[str], cwd: Optional[str]) -> int:
        try:
            result = subprocess.run(
                cmd, cwd=cwd, capture_output=True, text=True, timeout=120,
            )
            if result.returncode != 0:
                logger.error("DVC command failed: %s\n%s", cmd, result.stderr)
            else:
                logger.info("DVC OK: %s", cmd)
            return result.returncode
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            logger.error("DVC error: %s", exc)
            return -1


# ===========================================================================
# MLflow
# ===========================================================================

@dataclass
class MLflowRunConfig:
    """Parameters for a single MLflow experiment run."""
    experiment_name: str              = "tkimage_studio"
    run_name: Optional[str]           = None
    tracking_uri: str                 = "http://localhost:5000"
    params: dict[str, Any]            = field(default_factory=dict)
    metrics: dict[str, float]         = field(default_factory=dict)
    artifacts: list[str]              = field(default_factory=list)  # local paths
    tags: dict[str, str]              = field(default_factory=dict)


class MLflowIntegration:
    """Log experiments, metrics, and artifacts to an MLflow tracking server."""

    def __init__(self, tracking_uri: str = "http://localhost:5000") -> None:
        self._uri = tracking_uri

    @staticmethod
    def is_available() -> bool:
        try:
            import mlflow  # noqa: F401
            return True
        except ImportError:
            return False

    def log_run(self, config: MLflowRunConfig) -> Optional[str]:
        """Create a new MLflow run and log params, metrics, artifacts.

        Returns the run ID on success, None on failure.
        """
        if not self.is_available():
            logger.error("mlflow non installé — pip install mlflow")
            return None
        try:
            import mlflow  # type: ignore[import]  # noqa: PLC0415
            mlflow.set_tracking_uri(config.tracking_uri or self._uri)
            mlflow.set_experiment(config.experiment_name)
            with mlflow.start_run(run_name=config.run_name) as run:
                for k, v in config.params.items():
                    mlflow.log_param(k, v)
                for k, v in config.metrics.items():
                    mlflow.log_metric(k, v)
                for k, v in config.tags.items():
                    mlflow.set_tag(k, v)
                for artifact_path in config.artifacts:
                    if os.path.exists(artifact_path):
                        mlflow.log_artifact(artifact_path)
                run_id = run.info.run_id
            logger.info("MLflow run logged: %s", run_id)
            return run_id
        except Exception as exc:
            logger.error("MLflow log_run failed: %s", exc)
            return None

    def log_dataset_health(
        self,
        quality_summary: dict[str, float],
        n_images: int,
        n_annotated: int,
        experiment_name: str = "dataset_health",
    ) -> Optional[str]:
        """Convenience wrapper to log dataset quality metrics to MLflow."""
        metrics = {
            "n_images":          float(n_images),
            "n_annotated":       float(n_annotated),
            "annotation_rate":   n_annotated / max(n_images, 1),
            **{f"quality_{k}": v for k, v in quality_summary.items()},
        }
        return self.log_run(MLflowRunConfig(
            experiment_name=experiment_name,
            run_name="dataset_health_check",
            tracking_uri=self._uri,
            metrics=metrics,
        ))
