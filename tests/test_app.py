"""Unified application entry-point tests."""

import subprocess
import sys
import unittest
from unittest.mock import patch


class ApplicationEntryPointTests(unittest.TestCase):
    def test_module_entry_point_shows_help_without_side_effects(self):
        result = subprocess.run(
            [sys.executable, "-m", "backend"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Football Predictor", result.stdout)
        self.assertIn("usage:", result.stdout)

    def test_module_entry_point_reports_version(self):
        result = subprocess.run(
            [sys.executable, "-m", "backend", "--version"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Football Predictor", result.stdout)

    def test_each_stage_subcommand_uses_its_existing_cli(self):
        from backend.app import STAGE_MODULES

        for command in STAGE_MODULES:
            with self.subTest(command=command):
                result = subprocess.run(
                    [sys.executable, "-m", "backend", command, "--help"],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout.lower())

    def test_workflow_plan_is_ordered_and_does_not_run_stages(self):
        from backend.app import main

        with patch("builtins.print") as output:
            self.assertEqual(main(["run"]), 0)
        plan = __import__("json").loads(output.call_args.args[0])
        self.assertEqual(
            plan["workflow"],
            ["import", "promote", "train", "predict", "settle", "analytics", "serve"],
        )
        self.assertEqual(plan["mode"], "plan")

    def test_workflow_rejects_incomplete_prediction_dependency(self):
        from backend.app import main

        with self.assertRaises(SystemExit) as error:
            main(["run", "--fixture", "fixture"])
        self.assertEqual(error.exception.code, 2)

    def test_registry_reports_only_verified_models_by_competition(self):
        import tempfile

        from backend.registry import Registry

        with tempfile.TemporaryDirectory() as directory:
            registry = Registry(directory)
            try:
                registry.register("model", "league:model", "v1",
                                  {"competition_id": "league"}, b"artifact")
                registry.register("model", "other:model", "v1",
                                  {"competition_id": "other"}, b"other")
                self.assertEqual(
                    registry.models_for(("league", "missing")),
                    {"league": [registry.connection.execute(
                        "SELECT id FROM entries WHERE name='league:model'"
                    ).fetchone()[0]]},
                )
            finally:
                registry.close()
