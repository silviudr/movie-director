"""Where a run's artefacts live on disk.

The layout is `<output_root>/runs/<run-id>/shots/<shot-id>/takes/<seed>/`, holding the job that was
sent, the clip that came back, and a `take.json` sidecar recording how to reproduce it.

Adopted in Phase 8 from option A of `backlog/2026-09-20-asset-store-and-provenance.md`. That note
bundled two questions; this settles the layout one. Whether an index is needed to *query* across
runs -- "every take that failed the burned-in-text check" -- is still open, and the sidecar is
deliberately the shape such an index would be built from.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from movie_director.schemas.assets import slugify
from movie_director.schemas.evaluation import EvaluationReport
from movie_director.schemas.take import Take

__all__ = [
    "CLIP_NAME",
    "CONCAT_LIST_NAME",
    "EVALUATION_NAME",
    "JOB_NAME",
    "KEPT_NAME",
    "KEYFRAMES_DIRNAME",
    "NORMALISED_DIRNAME",
    "REEL_NAME",
    "SIDECAR_NAME",
    "RunLayout",
    "new_run_id",
]

CLIP_NAME = "clip.mp4"
JOB_NAME = "job.json"
SIDECAR_NAME = "take.json"
EVALUATION_NAME = "evaluation.json"
KEPT_NAME = "kept.json"
"""Beside a take that failed its evaluation but was kept as the best of N, so resume reuses it."""
KEYFRAMES_DIRNAME = "keyframes"
REEL_NAME = "reel.mp4"
NORMALISED_DIRNAME = "normalised"
CONCAT_LIST_NAME = "concat.txt"


def new_run_id() -> str:
    """A sortable run identifier: UTC timestamp plus a short random suffix."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(3)}"


class RunLayout(BaseModel):
    """Path construction for one run's outputs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    output_root: Path
    run_id: Annotated[str, Field(min_length=1)]

    @property
    def run_dir(self) -> Path:
        return self.output_root / "runs" / slugify(self.run_id)

    def shot_dir(self, shot_id: str) -> Path:
        """Slugified, so a shot id can never climb out of the run directory."""
        return self.run_dir / "shots" / slugify(shot_id)

    def take_dir(self, shot_id: str, seed: int) -> Path:
        return self.shot_dir(shot_id) / "takes" / str(seed)

    def ensure_take_dir(self, shot_id: str, seed: int) -> Path:
        directory = self.take_dir(shot_id, seed)
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def clip_path(self, shot_id: str, seed: int) -> Path:
        return self.take_dir(shot_id, seed) / CLIP_NAME

    def job_path(self, shot_id: str, seed: int) -> Path:
        return self.take_dir(shot_id, seed) / JOB_NAME

    def sidecar_path(self, shot_id: str, seed: int) -> Path:
        return self.take_dir(shot_id, seed) / SIDECAR_NAME

    def write_sidecar(self, take: Take) -> Path:
        """Record a take beside the clip it produced."""
        path = self.sidecar_path(take.shot_id, take.seed)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(take.model_dump_json(indent=2))
        return path

    def kept_path(self, shot_id: str, seed: int) -> Path:
        return self.take_dir(shot_id, seed) / KEPT_NAME

    def evaluation_path(self, shot_id: str, seed: int) -> Path:
        return self.take_dir(shot_id, seed) / EVALUATION_NAME

    def keyframes_dir(self, shot_id: str, seed: int) -> Path:
        return self.take_dir(shot_id, seed) / KEYFRAMES_DIRNAME

    def write_evaluation(self, report: EvaluationReport, *, seed: int) -> Path:
        """Record a verdict beside the take it judged.

        The seed is passed explicitly because a report identifies its take by shot and attempt,
        while the directory is keyed by seed -- the thing that actually distinguishes two renders.
        """
        path = self.evaluation_path(report.shot_id, seed)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report.model_dump_json(indent=2))
        return path

    @property
    def normalised_dir(self) -> Path:
        return self.run_dir / NORMALISED_DIRNAME

    def normalised_path(self, index: int, shot_id: str) -> Path:
        return self.normalised_dir / f"{index:03d}-{slugify(shot_id)}.mp4"

    @property
    def reel_path(self) -> Path:
        return self.run_dir / REEL_NAME

    @property
    def concat_list_path(self) -> Path:
        return self.run_dir / CONCAT_LIST_NAME
