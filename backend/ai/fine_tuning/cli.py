"""
Command-Line & Programmatic CLI Workflow — AI-11.

Provides high-level operational commands for:
- validating datasets
- inspecting fingerprints and metadata
- deterministic splitting
- decision gate evaluation
- adapter training
- adapter promotion and rollback
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from ai.fine_tuning.adapters import AdapterManager
from ai.fine_tuning.checkpoints import CheckpointManager
from ai.fine_tuning.config import get_default_training_config
from ai.fine_tuning.formatting import DatasetFormatter
from ai.fine_tuning.gate import BaselineTracker, FineTuningDecisionGate
from ai.fine_tuning.schemas import (
    AdapterStatus,
    DatasetSplit,
    ReviewStatus,
    SourceType,
    TaskType,
    TrainingExample,
)
from ai.fine_tuning.splitting import DatasetSplitter
from ai.fine_tuning.trainer import FineTuningTrainer
from ai.fine_tuning.validation import DatasetValidator
from ai.fine_tuning.versioning import compute_dataset_fingerprint, generate_dataset_metadata


class FineTuningPipelineCLI:
    """Entry point for executing fine-tuning pipeline steps."""

    def __init__(
        self,
        adapters_dir: str = "models/adapters",
        checkpoints_dir: str = "models/checkpoints",
        baselines_file: str = "models/baselines.json"
    ):
        self.adapter_manager = AdapterManager(adapters_dir=adapters_dir)
        self.checkpoint_manager = CheckpointManager(checkpoints_dir=checkpoints_dir)
        self.baseline_tracker = BaselineTracker(storage_path=baselines_file)
        self.validator = DatasetValidator(strict_schema=True)

    def load_examples_from_file(self, file_path: str | Path) -> List[TrainingExample]:
        """Load examples from JSON or JSONL."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        records: List[Dict[str, Any]] = []
        if path.suffix == ".jsonl":
            records = DatasetFormatter.read_jsonl(path)
        else:
            with open(path, "r", encoding="utf-8") as f:
                content = json.load(f)
                if isinstance(content, list):
                    records = content
                elif isinstance(content, dict) and "examples" in content:
                    records = content["examples"]
                else:
                    records = [content]

        examples: List[TrainingExample] = []
        for r in records:
            examples.append(TrainingExample(**r))
        return examples

    def validate_dataset(self, file_path: str | Path) -> Dict[str, Any]:
        """Validate dataset file and return audit summary."""
        raw_records = DatasetFormatter.read_jsonl(file_path) if str(file_path).endswith(".jsonl") else None
        if raw_records is None:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                raw_records = data if isinstance(data, list) else data.get("examples", [])

        valid_examples = []
        errors = []
        for r in raw_records:
            item_errors = self.validator.validate_example(r)
            if item_errors:
                errors.extend(item_errors)
            else:
                valid_examples.append(TrainingExample(**r))

        return {
            "total_records": len(raw_records),
            "valid_records": len(valid_examples),
            "error_count": len(errors),
            "errors": [
                {"id": e.example_id, "field": e.field, "code": e.error_code, "msg": e.message}
                for e in errors
            ],
            "is_valid": len(errors) == 0,
        }

    def inspect_dataset(self, examples: List[TrainingExample], name: str = "dataset") -> Dict[str, Any]:
        """Inspect and return fingerprint, counts, and task distribution."""
        fingerprint = compute_dataset_fingerprint(examples, dataset_name=name)
        meta = generate_dataset_metadata(name, "1.0.0", examples)
        return meta.model_dump()

    def split_and_save(
        self,
        examples: List[TrainingExample],
        output_dir: str | Path,
        seed: int = 42,
        train_ratio: float = 0.8,
        val_ratio: float = 0.1,
        test_ratio: float = 0.1,
    ) -> DatasetSplit:
        """Deterministically split and save JSONL files."""
        splitter = DatasetSplitter(
            train_ratio=train_ratio,
            val_ratio=val_ratio,
            test_ratio=test_ratio,
            seed=seed,
        )
        split = splitter.split(examples)

        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        DatasetFormatter.write_jsonl(split.train, out_path / "train.jsonl")
        DatasetFormatter.write_jsonl(split.val, out_path / "val.jsonl")
        DatasetFormatter.write_jsonl(split.test, out_path / "test.jsonl")

        meta = generate_dataset_metadata(
            dataset_name="sales_dataset",
            dataset_version="v1.0.0",
            examples=examples,
            split=split,
            seed=seed,
        )
        with open(out_path / "dataset_metadata.json", "w", encoding="utf-8") as f:
            json.dump(meta.model_dump(), f, indent=2)

        return split

    def evaluate_gate(self, evidence: List[str]) -> Dict[str, Any]:
        """Evaluate whether fine-tuning is justified."""
        result = FineTuningDecisionGate.evaluate(evidence)
        return result.model_dump()

    def run_training(
        self,
        split: DatasetSplit,
        dataset_fingerprint: str,
        mock_mode: bool = False,
        epochs: int = 3,
        base_model: Optional[str] = None,
        use_groq_api: bool = True,
        upload_to_groq: bool = False,
        provider: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Execute Groq LoRA adapter training."""
        cfg = get_default_training_config(
            output_dir=str(self.adapter_manager.adapters_dir),
            mock_mode=mock_mode,
            base_model=base_model,
            use_groq_api=use_groq_api,
            upload_to_groq=upload_to_groq,
        )
        cfg.epochs = epochs
        trainer = FineTuningTrainer(
            config=cfg,
            checkpoint_manager=self.checkpoint_manager,
            adapter_manager=self.adapter_manager,
            provider=provider,
        )
        adapter_meta = trainer.train(split, dataset_fingerprint)
        return adapter_meta.model_dump()

    def run_evaluation(
        self,
        cases: Optional[List[Any]] = None,
        adapter_id: Optional[str] = None,
        adapter_path: Optional[str] = None,
        base_provider: Optional[Any] = None,
        adapter_provider: Optional[Any] = None,
        output_dir: str = "evaluation_reports",
        auto_promote: bool = False,
        save_report_files: bool = True,
    ) -> Dict[str, Any]:
        """
        Execute AI-12 Model Evaluation on Groq Cloud API (base vs LoRA adapter),
        persist evaluation metrics into AdapterManager, and optionally evaluate promotion.
        """
        from evaluation.config import EvaluationConfig
        from evaluation.datasets import compute_eval_dataset_fingerprint, get_golden_benchmark
        from evaluation.metrics import calculate_task_summaries
        from evaluation.reporting import evaluate_production_readiness, save_reports
        from evaluation.runners import EvaluationRunner

        eval_cases = cases or get_golden_benchmark()
        dataset_fp = compute_eval_dataset_fingerprint(eval_cases)
        eval_cfg = EvaluationConfig(output_dir=output_dir)

        resolved_adapter_path = adapter_path
        if adapter_id and not resolved_adapter_path:
            adapter_meta = self.adapter_manager.get_adapter(adapter_id)
            if not adapter_meta:
                raise ValueError(f"Adapter '{adapter_id}' not found.")
            resolved_adapter_path = adapter_meta.adapter_path

        base_runner = EvaluationRunner(provider=base_provider, use_groq=True)
        base_results = base_runner.run_all_sync(eval_cases)

        adapter_results = None
        if resolved_adapter_path or adapter_provider is not None:
            ad_runner = EvaluationRunner(
                provider=adapter_provider,
                adapter_path=resolved_adapter_path,
                use_groq=True,
            )
            adapter_results = ad_runner.run_all_sync(eval_cases)

        run_id = f"eval_groq_{int(time.time())}"
        report = evaluate_production_readiness(
            results=base_results,
            config=eval_cfg,
            run_id=run_id,
            model_name=eval_cfg.model_name,
            dataset_fingerprint=dataset_fp,
            adapter_results=adapter_results,
        )

        report_paths: Dict[str, str] = {}
        if save_report_files:
            json_path, md_path = save_reports(report, output_dir=output_dir)
            report_paths = {"json": str(json_path), "markdown": str(md_path)}

        if adapter_id and adapter_results is not None:
            ad_passed = sum(1 for r in adapter_results if r.passed)
            ad_pass_rate = round(ad_passed / max(1, len(adapter_results)), 4)
            ad_summaries = calculate_task_summaries(adapter_results)
            avg_schema = round(
                sum(t.schema_valid_rate for t in ad_summaries.values()) / max(1, len(ad_summaries)),
                4,
            )
            base_pass_rate = round(
                sum(1 for r in base_results if r.passed) / max(1, len(base_results)),
                4,
            )
            baseline_rec = self.baseline_tracker.record_baseline(
                task="all_platform_tasks",
                metric_name="pass_rate",
                metric_value=base_pass_rate,
                dataset_version="eval_v1",
                model_name=eval_cfg.model_name,
            )
            self.adapter_manager.record_evaluation(
                adapter_id=adapter_id,
                evaluation_metrics={"pass_rate": ad_pass_rate, "schema_valid_rate": avg_schema},
                baseline=baseline_rec,
            )
            if auto_promote and report.promotion_recommendation.value == "PROMOTE":
                self.adapter_manager.promote_adapter(
                    adapter_id=adapter_id,
                    promoted_by="groq_eval_gate",
                    baseline=baseline_rec,
                    target_metric="pass_rate",
                    min_improvement_delta=0.0,
                )

        return {
            "report": report.model_dump(),
            "report_paths": report_paths,
        }
