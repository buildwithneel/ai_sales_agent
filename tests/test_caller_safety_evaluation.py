"""Phase 7 tests: Multilingual Safety Evaluation Benchmark & Metrics."""

import os
import sys
import unittest

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(WORKSPACE_ROOT, "backend")
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from evaluation.caller_safety_eval import run_multilingual_evaluation


class TestCallerSafetyEvaluation(unittest.TestCase):
    def test_multilingual_evaluation_meets_high_precision_targets(self):
        report = run_multilingual_evaluation()
        print("\n[Caller Safety Eval Report]", report)

        self.assertGreaterEqual(report["total_cases"], 36)
        self.assertEqual(report["fp"], 0, f"Unexpected false positives: {report['failures']}")
        self.assertEqual(report["fn"], 0, f"Unexpected false negatives: {report['failures']}")
        self.assertGreaterEqual(report["precision"], 0.95)
        self.assertGreaterEqual(report["recall"], 0.95)
        self.assertLessEqual(report["false_positive_rate"], 0.05)
        self.assertEqual(report["speaker_attribution_accuracy"], 1.0)
        self.assertEqual(report["block_decision_accuracy"], 1.0)


if __name__ == "__main__":
    unittest.main()
