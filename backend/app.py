"""Unified command-line entry point for Football Predictor."""

import argparse
import sys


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


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m backend",
        description="Run Football Predictor workflows and application stages.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="Football Predictor 1.0",
    )
    return parser


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if not arguments:
        parser.print_help()
        return 0
    if arguments[0] in ("-h", "--help", "--version"):
        parser.parse_args(arguments)
        return 0
    command, stage_arguments = arguments[0], arguments[1:]
    module_name = STAGE_MODULES.get(command)
    if module_name is None:
        parser.error(f"unknown command {command!r}")

    from importlib import import_module

    original_argv = sys.argv
    try:
        sys.argv = [f"python -m {module_name}", *stage_arguments]
        import_module(module_name).main()
    finally:
        sys.argv = original_argv
    return 0
