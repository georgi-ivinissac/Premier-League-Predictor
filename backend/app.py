"""Unified command-line entry point for Football Predictor."""

import argparse
import hashlib
import json
import logging
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


STAGE_MODULES = {
    "import": "backend.dataset_import",
    "profiles": "backend.profiles",
    "rate": "backend.ratings",
    "train": "backend.train_context",
    "predict": "backend.forecasting",
    "settle": "backend.settlement",
    "recruit": "backend.recruitment",
    "value": "backend.valuations",
    "analytics": "backend.historical_analytics",
    "serve": "backend.serve",
}

WORKFLOW_ORDER = ("import", "promote", "train", "predict", "settle", "analytics", "serve")


class JsonLogFormatter(logging.Formatter):
    def format(self, record):
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            event["exception"] = self.formatException(record.exc_info)
        return json.dumps(event, ensure_ascii=False)


def configure_logging():
    level_name = os.environ.get("FOOTBALL_PREDICTOR_LOG_LEVEL", "INFO").upper()
    level = logging.getLevelName(level_name)
    if not isinstance(level, int):
        raise ValueError("FOOTBALL_PREDICTOR_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
    root = logging.getLogger()
    root.setLevel(level)
    if not any(getattr(handler, "_football_predictor", False) for handler in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        handler._football_predictor = True
        root.addHandler(handler)


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_run_manifest(config, database, imported, results, run_id):
    source_hashes = sorted({
        item["sha256"] for item in (imported or {}).get("provenance", [])
        if item.get("sha256")
    })
    forecast = results.get("predict")
    if forecast and "prediction" not in forecast:
        forecast = None
    model_registry_ids = results.get("train", {}).get("registered_model_ids", {})
    return {
        "schema_version": 1,
        "run_id": run_id,
        "configuration": {
            "path": str(config.settings_path),
            "sha256": config.config_hash,
        },
        "inputs": {
            "import_run_id": (imported or {}).get("run", {}).get("run_id"),
            "source_sha256": source_hashes,
            "canonical_database": {
                "path": str(Path(database).resolve()),
                "sha256": _sha256_file(database) if Path(database).is_file() else None,
            },
        },
        "versions": {
            "registered_models": model_registry_ids,
            "forecast_model": forecast.get("model_version") if forecast else None,
            "forecast_features": forecast.get("feature_version") if forecast else None,
            "forecast_dataset": forecast.get("dataset_id") if forecast else None,
        },
        "results": results,
    }


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m backend",
        description="Run Football Predictor workflows and application stages.",
        epilog=("Commands: run, schedule, estimate, import, profiles, rate, train, "
                "predict, settle, recruit, value, analytics, serve."),
    )
    parser.add_argument(
        "--version",
        action="version",
        version="Football Predictor 1.0",
    )
    return parser


def workflow_parser():
    parser = argparse.ArgumentParser(
        prog="python -m backend run",
        description="Plan or execute the configured Football Predictor workflow.",
    )
    parser.add_argument("--config", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--execute", action="store_true",
                        help="run imports and requested downstream stages")
    parser.add_argument("--confirm-import", action="store_true",
                        help="confirm online source requests after reviewing the estimate")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--incremental", action="store_true",
                        help="import only the latest active season per competition")
    parser.add_argument("--train", action="store_true")
    parser.add_argument("--force-train", action="store_true",
                        help="retrain even when registered model artifacts are available")
    parser.add_argument("--fixture")
    parser.add_argument("--forecast-at")
    parser.add_argument("--model", choices=("frequency", "poisson"), default="poisson")
    parser.add_argument("--retrospective", action="store_true")
    parser.add_argument("--recorded-at")
    parser.add_argument("--settled-at")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--manifest", type=Path)
    return parser


def _run_workflow(arguments):
    from backend.config import DEFAULT_SETTINGS, load_config

    parser = workflow_parser()
    args = parser.parse_args(arguments)
    configure_logging()
    if bool(args.fixture) != bool(args.forecast_at):
        parser.error("--fixture and --forecast-at must be supplied together")
    config_path = args.config or DEFAULT_SETTINGS
    config = load_config(config_path)
    database = (args.database or config.canonical_directory / "football.sqlite").resolve()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    requested = ["import", "promote"]
    if args.train or args.force_train:
        requested.append("train")
    if args.fixture:
        requested.append("predict")
    if args.settled_at:
        requested.append("settle")
    if args.serve:
        requested.append("serve")
    plan = {
        "workflow": list(WORKFLOW_ORDER),
        "requested_stages": requested,
        "configuration": str(config_path.resolve()),
        "database": str(database),
        "mode": "execute" if args.execute else "plan",
        "incremental_import": args.incremental,
        "stage_dependencies": {
            "promote": ["import"],
            "train": ["canonical database"],
            "predict": ["canonical database", "fixture", "forecast time"],
            "settle": ["canonical database", "settlement time"],
            "analytics": ["canonical database"],
            "serve": ["canonical database", "web assets"],
        },
    }
    if not args.execute:
        print(json.dumps(plan, indent=2))
        return 0

    if not args.offline and not args.confirm_import:
        from backend.preflight import estimate_import

        estimate = estimate_import(config)
        print(json.dumps({"preflight": estimate}, indent=2))
        parser.error("online imports require --confirm-import after reviewing `python -m backend estimate`")

    from backend.canonical import CanonicalStore
    from backend.canonical_import import promote_import
    from backend.dataset_import import run_import
    from backend.forecasting import create_forecast, save_forecast
    from backend.settlement import settle_forecasts

    import_config = load_config(config_path)
    imported = run_import(
        import_config, offline=True if args.offline else None,
        incremental=args.incremental,
    )
    promoted = promote_import(import_config, imported["directory"], database)
    results = {"import": imported["run"], "promote": promoted}
    if args.train or args.force_train:
        from backend.registry import Registry
        from backend.verify_baselines import LEAGUES

        from backend.artifacts import artifact_paths

        registry_root = artifact_paths(import_config, database).model_registry
        with Registry(registry_root) as registry:
            model_ids = registry.models_for(LEAGUES)
        missing = sorted(set(LEAGUES) - set(model_ids))
        if args.force_train or missing:
            _dispatch("train", ["--config", str(config_path), "--database", str(database)])
            with Registry(registry_root) as registry:
                registered_model_ids = registry.models_for(LEAGUES)
            results["train"] = {
                "status": "trained",
                "previously_available": sorted(model_ids),
                "missing_before_training": missing,
                "registered_model_ids": registered_model_ids,
            }
        else:
            results["train"] = {
                "status": "reused",
                "model_ids": model_ids,
                "registered_model_ids": model_ids,
            }
    if args.fixture:
        with CanonicalStore(database) as store:
            forecast = create_forecast(
                store, args.fixture, args.forecast_at, model=args.model,
                retrospective=args.retrospective, recorded_at=args.recorded_at,
            )
            forecast["id"] = save_forecast(store, forecast)
        results["predict"] = forecast
    if args.settled_at:
        with CanonicalStore(database) as store:
            results["settle"] = settle_forecasts(store, args.settled_at)
    if args.serve:
        _dispatch("serve", ["--database", str(database)])
    from backend.artifacts import artifact_paths

    manifest_path = args.manifest or (
        artifact_paths(import_config, database).application_runs / (run_id + ".json")
    )
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = build_run_manifest(import_config, database, imported, results, run_id)
    manifest["workflow"] = plan
    manifest_path.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n",
                              encoding="utf-8")
    print(json.dumps({"manifest": str(manifest_path), **manifest}, indent=2, allow_nan=False))
    return 0


def _dispatch(command, stage_arguments):
    from importlib import import_module

    module_name = STAGE_MODULES[command]
    original_argv = sys.argv
    try:
        sys.argv = [f"python -m {module_name}", *stage_arguments]
        import_module(module_name).main()
    finally:
        sys.argv = original_argv


def _schedule_workflow(arguments):
    from backend.config import ConfigError, DEFAULT_SETTINGS, load_config
    from backend.temporal import DataError

    parser = argparse.ArgumentParser(
        prog="python -m backend schedule",
        description="Run the incremental import workflow on a recurring interval.",
    )
    parser.add_argument("--config", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--interval-seconds", type=int)
    parser.add_argument("--runs", type=int,
                        help="stop after this many runs; omit to run until interrupted")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(arguments)
    if args.interval_seconds is not None and args.interval_seconds < 1:
        parser.error("--interval-seconds must be positive")
    if args.runs is not None and args.runs < 1:
        parser.error("--runs must be positive")

    config_path = args.config or DEFAULT_SETTINGS
    config = load_config(config_path)
    interval = args.interval_seconds or min(
        provider.refresh_seconds["results"] for provider in config.providers.values()
        if provider.enabled
    )
    configure_logging()
    logger = logging.getLogger("backend.app.scheduler")
    workflow_args = ["--execute", "--incremental", "--config", str(config_path)]
    if args.database:
        workflow_args.extend(("--database", str(args.database)))
    if args.offline:
        workflow_args.append("--offline")

    count = 0
    while args.runs is None or count < args.runs:
        count += 1
        try:
            _run_workflow(workflow_args)
        except (ConfigError, DataError, OSError, ValueError) as exc:
            logger.exception("Scheduled refresh %d failed: %s", count, exc)
        if args.runs is not None and count >= args.runs:
            break
        logger.info("Next scheduled refresh in %d seconds", interval)
        time.sleep(interval)
    return 0


def main(argv=None):
    from backend.config import ConfigError
    from backend.temporal import DataError

    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if not arguments:
        parser.print_help()
        return 0
    if arguments[0] in ("-h", "--help", "--version"):
        parser.parse_args(arguments)
        return 0
    command = arguments[0]
    try:
        if command == "estimate":
            return _estimate(arguments[1:])
        if command == "run":
            return _run_workflow(arguments[1:])
        if command == "schedule":
            return _schedule_workflow(arguments[1:])
        stage_arguments = arguments[1:]
        if command not in STAGE_MODULES:
            parser.error(f"unknown command {command!r}")
        configure_logging()
        _dispatch(command, stage_arguments)
        return 0
    except (ConfigError, DataError, OSError, ValueError, sqlite3.Error) as exc:
        _report_failure(command, exc)
        return 2


def _estimate(arguments):
    from backend.config import DEFAULT_SETTINGS, load_config
    from backend.preflight import estimate_import

    parser = argparse.ArgumentParser(
        prog="python -m backend estimate",
        description="Estimate configured import requests and raw storage without network access.",
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_SETTINGS)
    args = parser.parse_args(arguments)
    print(json.dumps(estimate_import(load_config(args.config)), indent=2))
    return 0


def _report_failure(command, error):
    from backend.config import ConfigError

    if isinstance(error, ConfigError):
        advice = "Validate settings with `python -m backend.config --config PATH`."
    elif isinstance(error, sqlite3.Error):
        advice = "Check the canonical database path and run import before this stage."
    elif isinstance(error, OSError):
        advice = "Check the configured paths, permissions, and available disk space."
    else:
        advice = "Check data coverage, identifiers, and the requested information cutoff."
    logging.getLogger("backend.app").error("%s failed: %s", command, error)
    print(f"{command} failed: {error}\n{advice}", file=sys.stderr)
