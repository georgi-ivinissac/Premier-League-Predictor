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

    @unittest.skipIf(
        os.environ.get("FOOTBALL_PREDICTOR_SKIP_FRESH_CHECKOUT_TEST"),
        "nested fresh-checkout test",
    )
    def test_documented_setup_commands_work_in_a_fresh_source_tree(self):
        import io
        import tarfile
        import tempfile
        from pathlib import Path

        repository = Path(__file__).resolve().parents[1]
        archive = subprocess.run(
            ["git", "archive", "--format=tar", "HEAD"],
            cwd=repository,
            check=True,
            capture_output=True,
        )
        with tempfile.TemporaryDirectory() as directory:
            checkout = Path(directory)
            with tarfile.open(fileobj=io.BytesIO(archive.stdout), mode="r:") as source:
                source.extractall(checkout, filter="data")
            environment = os.environ.copy()
            environment["FOOTBALL_PREDICTOR_SKIP_FRESH_CHECKOUT_TEST"] = "1"
            for arguments in (
                ["-m", "backend", "--help"],
                ["-m", "backend.config"],
                ["-m", "backend", "run"],
                ["-m", "unittest", "discover", "-s", "tests", "-q"],
            ):
                with self.subTest(arguments=arguments):
                    result = subprocess.run(
                        [sys.executable, *arguments],
                        cwd=checkout,
                        env=environment,
                        check=False,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)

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

    def test_run_manifest_traces_configuration_sources_database_and_model_versions(self):
        import tempfile

        from backend.app import build_run_manifest
        from backend.config import load_config

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "canonical.sqlite"
            database.write_bytes(b"canonical-snapshot")
            config = load_config()
            imported = {
                "run": {"run_id": "import-run"},
                "provenance": [{"sha256": "source-hash"}, {"sha256": "source-hash"}],
            }
            results = {
                "train": {"registered_model_ids": {"league": ["model-id"]}},
                "predict": {
                    "prediction": {},
                    "model_version": "poisson-v1",
                    "feature_version": "features-v1",
                    "dataset_id": "dataset-id",
                },
            }
            manifest = build_run_manifest(config, database, imported, results, "run-id")
        self.assertEqual(manifest["configuration"]["sha256"], config.config_hash)
        self.assertEqual(manifest["inputs"]["import_run_id"], "import-run")
        self.assertEqual(manifest["inputs"]["source_sha256"], ["source-hash"])
        self.assertIsNotNone(manifest["inputs"]["canonical_database"]["sha256"])
        self.assertEqual(manifest["versions"]["registered_models"]["league"], ["model-id"])
        self.assertEqual(manifest["versions"]["forecast_model"], "poisson-v1")
        self.assertEqual(manifest["versions"]["forecast_features"], "features-v1")
        self.assertEqual(manifest["versions"]["forecast_dataset"], "dataset-id")

    def test_online_workflow_requires_explicit_import_confirmation(self):
        from backend import app

        with patch("backend.preflight.estimate_import", return_value={"requests": {"total": 1}}):
            with patch("backend.dataset_import.run_import") as run_import:
                with self.assertRaises(SystemExit) as error:
                    app.main(["run", "--execute"])
        self.assertEqual(error.exception.code, 2)
        run_import.assert_not_called()

    def test_import_forecast_settlement_and_http_service_end_to_end(self):
        from dataclasses import replace
        from datetime import date, timedelta
        import io
        import json
        import tempfile
        import threading
        from http.server import ThreadingHTTPServer
        from urllib.request import urlopen

        from backend.canonical import CanonicalStore
        from backend.canonical_import import promote_import
        from backend.config import HistoricalRange, load_config
        from backend.dataset_import import club_identity, run_import
        from backend.forecasting import create_forecast, save_forecast
        from backend.serve import handler_for
        from backend.settlement import settle_forecasts
        from backend.sources import SourceStore

        class Response(io.BytesIO):
            status = 200

        teams = [f"Team {index} FC" for index in range(10)]
        pairs = [(teams[a], teams[b]) for a in range(len(teams))
                 for b in range(a + 1, len(teams))][:35]
        lines = ["= Premier League"]
        current_day = None
        for index, (home, away) in enumerate(pairs):
            match_day = date(2024, 1, 1) + timedelta(days=index // 4)
            if match_day != current_day:
                current_day = match_day
                lines.append(match_day.strftime("%a %b %d %Y"))
            lines.append(f"  {home} v {away} {index % 4}-{(index + 1) % 3}")
        source_data = ("\n".join(lines) + "\n").encode("utf-8")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = load_config()
            config = replace(
                original,
                enabled_competitions=("eng-premier-league",),
                historical=HistoricalRange(2024, 2024),
                cache=replace(original.cache, directory=root / "cache"),
                raw_directory=root / "raw",
                output_directory=root / "derived" / "imports",
                canonical_directory=root / "canonical",
                derived_directory=root / "derived",
                reports_directory=root / "reports",
            )
            source = SourceStore(
                config,
                opener=lambda request, timeout: Response(source_data),
                sleep=lambda seconds: None,
                clock=lambda: 1000.0,
            )
            imported = run_import(config, season_starts=[2023], store=source)
            self.assertEqual(imported["run"]["match_count"], 35)

            database = config.canonical_directory / "football.sqlite"
            promoted = promote_import(config, imported["directory"], database)
            self.assertEqual(promoted["fixtures"], 35)

            forecast_at = "2024-02-10T10:00:00Z"
            scheduled_date = "2024-02-11"
            home_id = club_identity(config, "GB", teams[0])[0]
            away_id = club_identity(config, "GB", teams[1])[0]
            with CanonicalStore(database) as store:
                fixture = {
                    "id": "fixture-e2e",
                    "competition_id": "eng-premier-league",
                    "season_id": "eng-premier-league:2023",
                    "home_club_id": home_id,
                    "away_club_id": away_id,
                    "scheduled_date": scheduled_date,
                    "scheduled_time": None,
                    "actual_date": None,
                    "actual_time": None,
                    "status": "scheduled",
                    "source_timezone": None,
                    "round": None,
                    "neutral_site": 0,
                }
                store.put(
                    "fixture", fixture,
                    {"provider": "test", "source": "fixture:e2e"},
                    first_known_at=forecast_at,
                )
                forecast = create_forecast(
                    store, fixture["id"], forecast_at,
                    retrospective=True, min_train=30,
                )
                forecast_id = save_forecast(store, forecast)
                store.put(
                    "result",
                    {"id": "fixture-e2e:result", "fixture_id": fixture["id"],
                     "regular_home_goals": 2, "regular_away_goals": 1},
                    {"provider": "test", "source": "result:e2e"},
                    first_known_at="2024-02-11T18:00:00Z",
                    event_at="2024-02-11",
                )
                completed = dict(fixture, status="completed", actual_date=scheduled_date)
                store.put(
                    "fixture", completed,
                    {"provider": "test", "source": "fixture:e2e"},
                    first_known_at="2024-02-11T18:00:00Z",
                    event_at="2024-02-11",
                )
                settlement = settle_forecasts(store, "2024-02-11T19:00:00Z")
            self.assertEqual(len(settlement["created_events"]), 1)

            handler = handler_for(database)
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = (f"http://127.0.0.1:{server.server_address[1]}"
                       "/api/fixtures?competition_id=eng-premier-league&status=historical")
                with urlopen(url) as response:
                    payload = json.loads(response.read())
                item = next(row for row in payload["data"]
                            if row["fixture"]["id"] == "fixture-e2e")
                self.assertEqual(item["result"]["regular_home_goals"], 2)
                self.assertEqual(item["forecast"]["id"], forecast_id)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)
                handler.close_store()
