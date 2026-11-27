"""Offline training run ledger & declarative TRL LoRA/SFT/DPO/GRPO recipe builder."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from ..runtime_paths import project_root


def resolve_training_registry_db(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    override = (os.environ.get("HINAA_TRAINING_REGISTRY_DB") or "").strip()
    if override:
        return Path(override)
    return project_root() / ".hina" / "training_runs.db"


def _file_sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_trl_training_recipe(
    *,
    mode: str = "sft",
    dataset_path: str | Path,
    base_model: str = "Qwen/Qwen2.5-7B-Instruct",
    output_dir: str = "artifacts/training/hina-lora-out",
    epochs: int = 2,
    learning_rate: float = 2e-5,
    lora_r: int = 16,
    lora_alpha: int = 32,
) -> dict[str, Any]:
    """Generate a declarative offline training recipe without running live weight updates."""
    norm_mode = (mode or "sft").strip().lower()
    if norm_mode not in {"sft", "dpo", "grpo"}:
        norm_mode = "sft"
    ds_path = Path(dataset_path)
    dataset_sha256 = _file_sha256(ds_path)
    trainer_cls = {"sft": "SFTTrainer", "dpo": "DPOTrainer", "grpo": "GRPOTrainer"}[norm_mode]

    recipe = {
        "schema_version": 1,
        "mode": norm_mode,
        "trainer": f"trl.{trainer_cls}",
        "online_weight_update": False,
        "requires_manual_gpu_launch": True,
        "base_model": base_model,
        "dataset_path": str(ds_path),
        "dataset_sha256": dataset_sha256,
        "output_dir": output_dir,
        "hyperparameters": {
            "num_train_epochs": max(1, int(epochs)),
            "learning_rate": float(learning_rate),
            "per_device_train_batch_size": 2,
            "gradient_accumulation_steps": 8,
            "bf16": True,
            "max_seq_length": 4096,
        },
        "peft_lora": {
            "r": int(lora_r),
            "lora_alpha": int(lora_alpha),
            "lora_dropout": 0.05,
            "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj"],
        },
    }
    yaml_lines = [
        f"mode: {norm_mode}",
        f"trainer: trl.{trainer_cls}",
        "online_weight_update: false",
        "requires_manual_gpu_launch: true",
        f"base_model: \"{base_model}\"",
        f"dataset_path: \"{str(ds_path).replace(chr(92), '/')}\"",
        f"dataset_sha256: \"{dataset_sha256}\"",
        f"output_dir: \"{output_dir}\"",
        "hyperparameters:",
        f"  num_train_epochs: {recipe['hyperparameters']['num_train_epochs']}",
        f"  learning_rate: {recipe['hyperparameters']['learning_rate']}",
        "  per_device_train_batch_size: 2",
        "  gradient_accumulation_steps: 8",
        "  bf16: true",
        "  max_seq_length: 4096",
        "peft_lora:",
        f"  r: {int(lora_r)}",
        f"  lora_alpha: {int(lora_alpha)}",
        "  lora_dropout: 0.05",
        "  target_modules: [q_proj, k_proj, v_proj, o_proj]",
    ]
    recipe["yaml_text"] = "\n".join(yaml_lines) + "\n"
    return recipe


class TrainingRunRegistry:
    """SQLite ledger recording audited offline dataset exports and staged training recipes."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = resolve_training_registry_db(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS training_runs (
                    run_id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    dataset_path TEXT NOT NULL,
                    dataset_sha256 TEXT NOT NULL,
                    example_count INTEGER NOT NULL,
                    policy_passed INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    online_weight_update INTEGER NOT NULL DEFAULT 0,
                    recipe_json TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                )
                """
            )

    def record_run(
        self,
        *,
        mode: str,
        dataset_path: str | Path,
        example_count: int,
        policy_passed: bool,
        recipe: dict[str, Any] | None = None,
        notes: str = "",
        run_id: str | None = None,
    ) -> dict[str, Any]:
        rid = run_id or f"train-{uuid.uuid4().hex[:10]}"
        ds = Path(dataset_path)
        sha = _file_sha256(ds)
        recipe_obj = dict(recipe or build_trl_training_recipe(mode=mode, dataset_path=ds))
        status = "staged_offline" if policy_passed else "blocked_by_policy"
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO training_runs (
                    run_id, mode, dataset_path, dataset_sha256, example_count,
                    policy_passed, status, online_weight_update, recipe_json, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    rid,
                    str(mode).lower(),
                    str(ds),
                    sha,
                    int(example_count),
                    1 if policy_passed else 0,
                    status,
                    json.dumps(recipe_obj, ensure_ascii=False),
                    str(notes or "")[:500],
                    now,
                ),
            )
        return self.get_run(rid) or {}

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM training_runs WHERE run_id = ?", (run_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM training_runs ORDER BY created_at DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        try:
            recipe = json.loads(str(row["recipe_json"]))
        except Exception:
            recipe = {}
        return {
            "run_id": str(row["run_id"]),
            "mode": str(row["mode"]),
            "dataset_path": str(row["dataset_path"]),
            "dataset_sha256": str(row["dataset_sha256"]),
            "example_count": int(row["example_count"]),
            "policy_passed": bool(row["policy_passed"]),
            "status": str(row["status"]),
            "online_weight_update": bool(row["online_weight_update"]),
            "recipe": recipe,
            "notes": str(row["notes"]),
            "created_at": float(row["created_at"]),
        }
