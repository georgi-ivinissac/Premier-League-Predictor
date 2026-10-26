"""Unified application entry-point tests."""

import subprocess
import sys
import unittest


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
