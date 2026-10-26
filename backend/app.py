"""Unified command-line entry point for Football Predictor."""

import argparse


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
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
