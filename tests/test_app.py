"""Unified application entry-point tests."""

import subprocess
import sys
import unittest
import json
import logging
import os
from io import StringIO
from pathlib import Path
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
        self.assertIn("schedule", result.stdout)
        self.assertIn("predict", result.stdout)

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

    def test_artifact_layout_uses_distinct_roles_and_canonical_history(self):
        from backend.artifacts import artifact_paths
        from backend.config import load_config

        paths = artifact_paths(load_config())
        self.assertEqual(paths.import_staging.name, "imports")
        self.assertEqual(paths.model_registry.name, "registry")
        self.assertEqual(paths.feature_datasets.name, "context")
        self.assertEqual(paths.canonical_database.name, "football.sqlite")
        self.assertEqual(paths.service_assets.name, "web")
        self.assertNotEqual(paths.import_staging, paths.feature_datasets)

    def test_json_logging_emits_structured_event_and_validates_level(self):
        from backend.app import JsonLogFormatter, configure_logging

        record = logging.LogRecord("application", logging.INFO, "", 0, "stage ready", (), None)
        event = json.loads(JsonLogFormatter().format(record))
        self.assertEqual(event["logger"], "application")
        self.assertEqual(event["message"], "stage ready")
        self.assertIn("timestamp", event)
        with patch.dict(os.environ, {"FOOTBALL_PREDICTOR_LOG_LEVEL": "NOT_A_LEVEL"}):
            with self.assertRaisesRegex(ValueError, "LOG_LEVEL"):
                configure_logging()

    def test_scheduler_runs_incremental_workflow_at_configured_cadence(self):
        from backend import app

        with patch.object(app, "_run_workflow", return_value=0) as workflow:
            with patch.object(app.time, "sleep") as sleep:
                self.assertEqual(app.main(["schedule", "--runs", "2",
                                           "--interval-seconds", "3"]), 0)
        self.assertEqual(workflow.call_count, 2)
        self.assertTrue(all("--incremental" in call.args[0] for call in workflow.call_args_list))
        sleep.assert_called_once_with(3)

    def test_scheduler_rejects_nonpositive_interval(self):
        from backend import app

        with self.assertRaises(SystemExit) as error:
            app.main(["schedule", "--interval-seconds", "0", "--runs", "1"])
        self.assertEqual(error.exception.code, 2)

    def test_known_stage_failure_returns_actionable_message(self):
        from backend import app
        from backend.temporal import DataError

        output = StringIO()
        with patch.object(app, "_dispatch", side_effect=DataError("fixture unavailable")):
            with patch("sys.stderr", output):
                self.assertEqual(app.main(["predict", "--fixture", "missing"]), 2)
        self.assertIn("fixture unavailable", output.getvalue())
        self.assertIn("data coverage", output.getvalue())

    def test_import_estimate_uses_observed_raw_sizes_and_request_volume(self):
        from dataclasses import replace
        import tempfile

        from backend.config import HistoricalRange, load_config
        from backend.preflight import estimate_import

        with tempfile.TemporaryDirectory() as directory:
            raw_directory = Path(directory)
            (raw_directory / "sample.raw").write_bytes(b"sample-data")
            config = replace(
                load_config(),
                enabled_competitions=("eng-premier-league",),
                historical=HistoricalRange(2025, 2025),
                raw_directory=raw_directory,
            )
            estimate = estimate_import(config)
        self.assertEqual(estimate["requests"]["total"], 2)
        self.assertEqual(estimate["requests"]["maximum_attempts"], 6)
        self.assertEqual(estimate["storage"]["largest_retained_raw_bytes"], 11)
        self.assertEqual(estimate["storage"]["projected_raw_bytes"], 22)
        self.assertEqual(
            estimate["api_cost"]["status"],
            "incomplete_pricing_or_currency_conversion_required",
        )
        self.assertIsNone(estimate["api_cost"]["maximum_total"])
        self.assertFalse(estimate["event_level_imports_supported"])

    def test_import_cost_estimate_uses_configured_rate_and_retry_ceiling(self):
        from dataclasses import replace
        import tempfile

        from backend.config import HistoricalRange, load_config
        from backend.preflight import estimate_import

        config = load_config()
        providers = dict(config.providers)
        providers["openfootball"] = replace(
            providers["openfootball"],
            cost_per_1000_requests=2.0,
            cost_currency="USD",
        )
        with tempfile.TemporaryDirectory() as directory:
            config = replace(
                config,
                enabled_competitions=("eng-premier-league",),
                historical=HistoricalRange(2025, 2025),
                providers=providers,
                raw_directory=Path(directory),
            )
            estimate = estimate_import(config)
        self.assertEqual(estimate["api_cost"]["provider_estimates"][0]["maximum_cost"], 0.012)
        self.assertEqual(estimate["api_cost"]["maximum_total"], 0.012)
        self.assertEqual(estimate["api_cost"]["currency"], "USD")

    def test_online_workflow_requires_explicit_import_confirmation(self):
        from backend import app

        with patch("backend.preflight.estimate_import", return_value={"requests": {"total": 1}}):
            with patch("backend.dataset_import.run_import") as run_import:
                with self.assertRaises(SystemExit) as error:
                    app.main(["run", "--execute"])
        self.assertEqual(error.exception.code, 2)
        run_import.assert_not_called()
