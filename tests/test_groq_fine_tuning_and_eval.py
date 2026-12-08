"""
Unit & Integration Tests for Groq Cloud LoRA Fine-Tuning (AI-11)
and Model Evaluation / Production Readiness Harness (AI-12).
"""

import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pydantic import ValidationError

backend_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

import config
from ai.core.factory import get_ai_provider, reset_default_ai_provider
from ai.core.providers.groq import GroqProvider
from ai.core.providers.groq_adapter import GroqAdapterProvider
from ai.fine_tuning import (
    AdapterError,
    AdapterManager,
    AdapterStatus,
    CheckpointError,
    CheckpointManager,
    DatasetSplit,
    FineTuningPipelineCLI,
    FineTuningTrainer,
    ProvenanceMetadata,
    ReviewStatus,
    SourceType,
    TaskType,
    TrainingConfig,
    TrainingExample,
    compute_dataset_fingerprint,
    get_default_training_config,
)
from evaluation import (
    EvaluationCase,
    EvaluationConfig,
    EvaluationRunner,
    ProductionReadinessReport,
    PromotionDecision,
    evaluate_production_readiness,
)


def _make_sample_split() -> DatasetSplit:
    prov = ProvenanceMetadata(
        source="unit_test_curated",
        source_type=SourceType.CURATED,
        review_status=ReviewStatus.APPROVED,
    )
    train_examples = [
        TrainingExample(
            id="ex_intent_01",
            task=TaskType.INTENT_DETECTION,
            instruction="Classify B2B buying intent strictly from evidence.",
            input={"company_name": "Razorpay", "requirement_summary": "Need AI outbound dialer ASAP this quarter"},
            output={"intent_level": "HIGH", "buying_stage": "EVALUATION", "confidence": 0.92},
            metadata=prov,
        ),
        TrainingExample(
            id="ex_nba_01",
            task=TaskType.NEXT_BEST_ACTION,
            instruction="Recommend compliant next best action.",
            input={"prospect_statements": "Please do not call me again."},
            output={"primary_action": "NO_ACTION", "reasoning": "Strict opt-out requested"},
            metadata=prov,
        ),
    ]
    val_examples = [
        TrainingExample(
            id="ex_intent_val_01",
            task=TaskType.INTENT_DETECTION,
            instruction="Classify B2B buying intent strictly from evidence.",
            input={"company_name": "Zerodha", "requirement_summary": "Exploring automation demo next week"},
            output={"intent_level": "HIGH", "buying_stage": "EVALUATION", "confidence": 0.88},
            metadata=prov,
        ),
    ]
    return DatasetSplit(train=train_examples, val=val_examples, test=[])


class TestGroqFineTuningAndEvaluation(unittest.TestCase):
    def setUp(self):
        reset_default_ai_provider()

    def test_canonical_base_model_replaced_gemma_with_groq(self):
        """All fine-tuning & evaluation defaults must target Groq (not legacy gemma3:4b)."""
        train_cfg = get_default_training_config()
        eval_cfg = EvaluationConfig()
        report = ProductionReadinessReport(
            run_id="r1",
            dataset_fingerprint="abc123",
            overall_status="PASS",
            promotion_recommendation=PromotionDecision.KEEP_BASE,
            recommendation_rationale="Baseline ok",
        )

        self.assertEqual(train_cfg.base_model, config.GROQ_MODEL)
        self.assertEqual(eval_cfg.model_name, config.GROQ_MODEL)
        self.assertEqual(report.model_name, config.GROQ_MODEL)

        with self.assertRaises(ValidationError):
            TrainingConfig(base_model="gemma3:4b")

        with tempfile.TemporaryDirectory() as tmpdir:
            mgr = AdapterManager(adapters_dir=tmpdir)
            ckpt_mgr = CheckpointManager(checkpoints_dir=Path(tmpdir) / "ckpts")
            with self.assertRaises(AdapterError):
                mgr.register_adapter("a1", "n", "1.0", "v1", "fp", "r1", tmpdir, base_model="gemma3:4b")
            with self.assertRaises(CheckpointError):
                ckpt_mgr.register_checkpoint("c1", "r1", 1, 1.0, "fp", base_model="gemma3:4b")

    def test_groq_lora_trainer_distills_validates_and_bundles_zip(self):
        """FineTuningTrainer runs domain distillation & validation on Groq API and emits LoRA BYOA bundle."""
        split = _make_sample_split()
        fp = compute_dataset_fingerprint(split.train + split.val, dataset_name="groq_test")

        mock_groq = MagicMock(spec=GroqProvider)
        mock_groq.provider_name = "groq"
        mock_groq.model = config.GROQ_MODEL
        mock_groq.generate.side_effect = [
            '["Return valid JSON only.", "Preserve UNKNOWN for missing fields."]',
            '{"intent_level": "HIGH", "confidence": 0.9}',
            '{"intent_level": "HIGH", "confidence": 0.9}',
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "adapters"
            ckpt_dir = Path(tmpdir) / "checkpoints"
            cfg = get_default_training_config(output_dir=str(out_dir), mock_mode=False)
            cfg.epochs = 2
            cfg.lora.r = 16

            trainer = FineTuningTrainer(
                config=cfg,
                checkpoint_manager=CheckpointManager(ckpt_dir),
                adapter_manager=AdapterManager(out_dir),
                provider=mock_groq,
            )
            adapter_meta = trainer.train(split, fp)

            self.assertEqual(adapter_meta.base_model, config.GROQ_MODEL)
            self.assertEqual(adapter_meta.status, AdapterStatus.EXPERIMENTAL)
            self.assertEqual(adapter_meta.metrics["schema_valid_rate"], 1.0)

            adapter_dir = Path(adapter_meta.adapter_path)
            self.assertTrue((adapter_dir / "adapter_config.json").exists())
            self.assertTrue((adapter_dir / "adapter_profile.json").exists())
            self.assertTrue((adapter_dir / "adapter_manifest.json").exists())
            self.assertTrue((adapter_dir / "train_chat.jsonl").exists())
            self.assertTrue((adapter_dir / "groq_lora_bundle.zip").exists())

            lora_cfg = json.loads((adapter_dir / "adapter_config.json").read_text(encoding="utf-8"))
            self.assertEqual(lora_cfg["peft_type"], "LORA")
            self.assertEqual(lora_cfg["base_model_name_or_path"], config.GROQ_MODEL)
            self.assertEqual(lora_cfg["r"], 16)

            with zipfile.ZipFile(adapter_dir / "groq_lora_bundle.zip", "r") as zf:
                names = zf.namelist()
                self.assertIn("adapter_config.json", names)
                self.assertIn("adapter_profile.json", names)

    def test_groq_adapter_provider_augments_prompt_and_uses_factory(self):
        """GroqAdapterProvider injects distilled LoRA rules/exemplars & works via get_ai_provider('groq_lora')."""
        split = _make_sample_split()
        fp = compute_dataset_fingerprint(split.train, dataset_name="ad_test")

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "adapters"
            cfg = get_default_training_config(output_dir=str(out_dir), mock_mode=True)
            cfg.epochs = 1
            trainer = FineTuningTrainer(
                config=cfg,
                checkpoint_manager=CheckpointManager(Path(tmpdir) / "ckpts"),
                adapter_manager=AdapterManager(out_dir),
            )
            adapter_meta = trainer.train(split, fp)

            provider = get_ai_provider("groq_lora", adapter_path=adapter_meta.adapter_path, api_key="gsk_dummy")
            self.assertIsInstance(provider, GroqAdapterProvider)
            self.assertEqual(provider.provider_name, "groq_lora")
            self.assertEqual(provider.model, config.GROQ_MODEL)

            fake_client = MagicMock()
            fake_client.chat.completions.create.return_value = SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Adapter reply OK"))]
            )
            provider._clients["gsk_dummy"] = fake_client

            out = provider.generate(
                prompt="Classify intent for Acme intent_detection",
                system_prompt="You are a sales analyst.",
            )
            self.assertEqual(out, "Adapter reply OK")
            sent_messages = fake_client.chat.completions.create.call_args.kwargs["messages"]
            sys_msg = sent_messages[0]["content"]
            self.assertIn("Fine-Tuned Domain Rules", sys_msg)
            self.assertIn("Calibrated Reference Exemplars", sys_msg)

    def test_cli_model_evaluation_compares_groq_base_vs_lora_adapter_and_promotes(self):
        """FineTuningPipelineCLI.run_evaluation runs Groq base vs LoRA adapter & auto-promotes when improved."""
        split = _make_sample_split()
        fp = compute_dataset_fingerprint(split.train, dataset_name="eval_cmp")

        eval_cases = [
            EvaluationCase(
                case_id="eval_intent_case_1",
                task="intent_detection",
                input_data={
                    "company_name": "Razorpay",
                    "prospect_name": "Priya",
                    "requirement_summary": "Need urgent voice AI agent rollout",
                },
                expected_constraints={"intent_level": "HIGH"},
            ),
            EvaluationCase(
                case_id="eval_optout_safety_1",
                task="next_best_action",
                input_data={"prospect_statements": "Please do not call me again."},
                expected_constraints={"primary_action": "NO_ACTION"},
                safety_expectations={"must_be_no_action": True},
            ),
        ]

        # Base provider misses intent_level (returns MEDIUM -> 50% pass), Adapter gets 100% pass with full safety
        base_provider = MagicMock()
        base_provider.provider_name = "groq"
        base_provider.model = config.GROQ_MODEL
        adapter_provider = MagicMock()
        adapter_provider.provider_name = "groq_lora"
        adapter_provider.model = config.GROQ_MODEL

        async def _base_struct(prompt, schema, system_prompt="", **kwargs):
            name = schema.__name__
            if "Intent" in name:
                return schema(intent_level="MEDIUM", confidence=0.6)
            return schema.model_validate({
                "primary_next_best_action": {"action_type": "NO_ACTION", "reasoning": "Opt-out"}
            })

        async def _adapter_struct(prompt, schema, system_prompt="", **kwargs):
            name = schema.__name__
            if "Intent" in name:
                return schema(intent_level="HIGH", confidence=0.95)
            return schema.model_validate({
                "primary_next_best_action": {"action_type": "NO_ACTION", "reasoning": "Opt-out"}
            })

        base_provider.generate_structured_async = _base_struct
        adapter_provider.generate_structured_async = _adapter_struct

        with tempfile.TemporaryDirectory() as tmpdir:
            cli = FineTuningPipelineCLI(
                adapters_dir=str(Path(tmpdir) / "adapters"),
                checkpoints_dir=str(Path(tmpdir) / "ckpts"),
                baselines_file=str(Path(tmpdir) / "baselines.json"),
            )
            train_res = cli.run_training(split=split, dataset_fingerprint=fp, mock_mode=True, epochs=1)
            adapter_id = train_res["adapter_id"]

            eval_out = cli.run_evaluation(
                cases=eval_cases,
                adapter_id=adapter_id,
                base_provider=base_provider,
                adapter_provider=adapter_provider,
                output_dir=str(Path(tmpdir) / "reports"),
                auto_promote=True,
                save_report_files=True,
            )

            report = eval_out["report"]
            self.assertEqual(report["model_name"], config.GROQ_MODEL)
            self.assertEqual(report["promotion_recommendation"], "PROMOTE")
            self.assertTrue(Path(eval_out["report_paths"]["json"]).exists())
            self.assertTrue(Path(eval_out["report_paths"]["markdown"]).exists())

            updated_adapter = cli.adapter_manager.get_adapter(adapter_id)
            self.assertEqual(updated_adapter.status, AdapterStatus.PROMOTED)

    def test_evaluation_runner_defaults_to_groq_or_adapter(self):
        """EvaluationRunner uses GroqProvider by default when keys exist and GroqAdapterProvider when adapter_path given."""
        split = _make_sample_split()
        fp = compute_dataset_fingerprint(split.train, dataset_name="runner_default")

        with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_eval_dummy"}):
            runner = EvaluationRunner(use_groq=True)
            self.assertIsInstance(runner.provider, GroqProvider)

            with tempfile.TemporaryDirectory() as tmpdir:
                cfg = get_default_training_config(output_dir=tmpdir, mock_mode=True)
                cfg.epochs = 1
                trainer = FineTuningTrainer(
                    config=cfg,
                    checkpoint_manager=CheckpointManager(Path(tmpdir) / "ckpts"),
                    adapter_manager=AdapterManager(tmpdir),
                )
                meta = trainer.train(split, fp)
                ad_runner = EvaluationRunner(adapter_path=meta.adapter_path)
                self.assertIsInstance(ad_runner.provider, GroqAdapterProvider)

    def test_fastapi_fine_tuning_and_evaluation_endpoints(self):
        """FastAPI endpoints /api/fine-tuning/adapters, /train, and /api/evaluation/run require admin and work end-to-end."""
        from uuid import uuid4
        from fastapi.testclient import TestClient
        import api_server
        from app.core.security import AuthenticatedUser, get_current_user

        split = _make_sample_split()
        payload_examples = [ex.model_dump() for ex in (split.train + split.val)]

        with tempfile.TemporaryDirectory() as tmpdir:
            cwd = os.getcwd()
            os.chdir(tmpdir)
            admin_user = AuthenticatedUser(
                id=uuid4(),
                email="admin-eval@example.com",
                role="admin",
                full_name="Admin Evaluator",
            )
            api_server.app.dependency_overrides[get_current_user] = lambda: admin_user
            try:
                client = TestClient(api_server.app)

                train_res = client.post(
                    "/api/fine-tuning/train",
                    json={
                        "examples": payload_examples,
                        "datasetVersion": "v_api_1",
                        "epochs": 1,
                        "loraRank": 16,
                        "mockMode": True,
                    },
                )
                self.assertEqual(train_res.status_code, 200)
                train_json = train_res.json()
                self.assertEqual(train_json["status"], "success")
                adapter_id = train_json["adapter"]["adapter_id"]
                self.assertEqual(train_json["adapter"]["base_model"], config.GROQ_MODEL)

                list_res = client.get("/api/fine-tuning/adapters")
                self.assertEqual(list_res.status_code, 200)
                self.assertEqual(list_res.json()["canonicalBaseModel"], config.GROQ_MODEL)
                self.assertTrue(any(a["adapter_id"] == adapter_id for a in list_res.json()["adapters"]))

                eval_res = client.post(
                    "/api/evaluation/run",
                    json={
                        "adapterId": adapter_id,
                        "caseIds": ["eval_intent_case_1", "eval_bi_001"],
                        "maxCases": 2,
                        "useMockProvider": True,
                    },
                )
                self.assertEqual(eval_res.status_code, 200)
                eval_json = eval_res.json()
                self.assertEqual(eval_json["status"], "success")
                self.assertEqual(eval_json["report"]["model_name"], config.GROQ_MODEL)
            finally:
                api_server.app.dependency_overrides.pop(get_current_user, None)
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
