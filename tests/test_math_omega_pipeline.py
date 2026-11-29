"""
tests/test_math_omega_pipeline.py — Unit Tests for REINMANN-MATHΩ-27B Pipeline & Safeguards
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from scripts.export_math_omega_dataset import ContaminationAuditor
from scripts.benchmark_math_omega import MathOmegaBenchmarkHarness, ContaminationError


class TestMathOmegaPipeline(unittest.TestCase):
    def test_01_configs_exist_and_valid(self) -> None:
        """All 4 phase configuration YAML files exist and have required hyperparameters."""
        import yaml
        configs = [
            "sft_agent_native.yaml",
            "sft_path_exploration.yaml",
            "sft_self_critique.yaml",
            "grpo_reinmann_agent.yaml",
        ]
        for cfg_name in configs:
            cfg_path = ROOT / "configs" / cfg_name
            self.assertTrue(cfg_path.exists(), f"Missing config: {cfg_name}")
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            self.assertIsInstance(data, dict)
            self.assertIn("training", data)
            self.assertIn("method", data["training"])

    def test_02_contamination_auditor_guards(self) -> None:
        """Auditor strictly rejects AIME 2026 and allows AIME 1983-2025."""
        auditor = ContaminationAuditor()
        
        # Forbidden cases
        clean1, r1 = auditor.audit_text("Solve AIME 2026 Problem 5 on modular lattices.")
        self.assertFalse(clean1)
        self.assertIn("aime 2026", r1.lower())

        clean2, r2 = auditor.audit_text("Evaluation on AIME_2026 test set.")
        self.assertFalse(clean2)

        # Allowed cases
        clean3, r3 = auditor.audit_text("Solve AIME 2024 Problem 12 on prime factorizations.")
        self.assertTrue(clean3)
        self.assertEqual(r3, "CLEAN")

        clean4, r4 = auditor.audit_text("Putnam 2023 Problem B3 on real symmetric matrices.")
        self.assertTrue(clean4)

    def test_03_training_manifest_integrity(self) -> None:
        """Dataset manifest validates contamination-free splits and sample counts."""
        manifest_path = ROOT / "data" / "math_omega_training_manifest.json"
        self.assertTrue(manifest_path.exists())
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        self.assertIn("splits", manifest)
        self.assertGreaterEqual(manifest["total_samples"], 40000)
        self.assertTrue(manifest["contamination_audit"]["aime_2026_excluded"])
        self.assertEqual(manifest["target_hardware"], "TPU v5e-8 (128GB HBM)")

    def test_04_benchmark_harness_suite(self) -> None:
        """Benchmark harness executes all tests without runtime failures."""
        harness = MathOmegaBenchmarkHarness()
        
        # Native Agent Zero-Prompt Test
        res_native = harness.test_agent_native()
        self.assertTrue(res_native["passed"])
        self.assertTrue(res_native["has_scratchpad"])
        self.assertTrue(res_native["has_claim"])
        self.assertTrue(res_native["has_self_check"])

        # Path Exploration Test
        res_paths = harness.test_path_exploration()
        self.assertTrue(res_paths["passed"])
        self.assertGreaterEqual(res_paths["paths_detected"], 5)

        # Self-Critique Test
        res_critique = harness.test_self_critique()
        self.assertTrue(res_critique["passed"])
        self.assertTrue(res_critique["detected_issue"])
        self.assertTrue(res_critique["flagged_nc_violation"])

        # AIME Contamination-Free Benchmark Test
        res_aime = harness.run_aime_2026_test(num_problems=5)
        self.assertTrue(res_aime["passed"])

        # ProofBench Formalization Test
        res_pb = harness.run_proofbench_test(num_theorems=5)
        self.assertTrue(res_pb["passed"])

    def test_05_tpu_notebook_structure(self) -> None:
        """Kaggle TPU notebook exists with valid JSON and expected TPU cells."""
        nb_path = ROOT / "ops" / "kaggle" / "train_math_omega_27b" / "train_math_omega_tpu_v5e.ipynb"
        self.assertTrue(nb_path.exists())
        with open(nb_path, "r", encoding="utf-8") as f:
            nb = json.load(f)
        self.assertIn("cells", nb)
        self.assertGreaterEqual(len(nb["cells"]), 5)
        # Check special tokens cell
        found_tokens = False
        for cell in nb["cells"]:
            src = "".join(cell.get("source", []))
            if "<scratchpad>" in src and "<self_check>" in src:
                found_tokens = True
                break
        self.assertTrue(found_tokens, "TPU notebook missing special token registration cell")

    def test_06_real_dataset_manifest_integrity(self) -> None:
        """Real dataset manifest validates 3,962 genuine math problems and clean contamination audit."""
        real_manifest_path = ROOT / "data" / "real_dataset_manifest.json"
        self.assertTrue(real_manifest_path.exists())
        with open(real_manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual(manifest["total_real_problems"], 3962)
        self.assertEqual(manifest["splits"]["real_aime_1983_2024"], 933)
        self.assertEqual(manifest["splits"]["real_proofnet_lean4"], 185)
        self.assertEqual(manifest["contamination_status"]["audit_verdict"], "CLEAN_CONTAMINATION_FREE")


if __name__ == "__main__":
    unittest.main()

