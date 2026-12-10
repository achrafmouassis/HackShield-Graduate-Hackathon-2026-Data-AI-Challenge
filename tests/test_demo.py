"""End-to-end regression checks for the English evidence browser."""

import os
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DemoTests(unittest.TestCase):
    def render(self, commands):
        process = subprocess.run([sys.executable, str(ROOT / "demo.py")], cwd=ROOT, input=commands,
                                 capture_output=True, encoding="utf-8", timeout=30,
                                 env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, "")
        return process.stdout

    def test_payment_uses_original_estimate_policy_and_two_clauses(self):
        output = self.render("1\npayment\nquit\n")
        for passage in ("Payment 1,550.00 EUR", "1,850.00 EUR", "300.00 EUR",
                        "repair-estimate.txt | page 1, line 5", "Montant total TTC: 1850 EUR",
                        "policies.json | JSON Pointer /0", "C-01 (conditions_met)", "C-05 (applied)"):
            self.assertIn(passage, output)

    def test_missing_and_contradictory_cases_show_distinct_handler_actions(self):
        output = self.render("2\nwhy\n3\nwhy\nquit\n")
        self.assertIn("Provide a dated, itemized repair estimate", output)
        self.assertIn("Coverage undetermined | Route fraud_review", output)
        self.assertIn("Incident date 2026-11-25 | Estimate date 2026-11-18", output)
        self.assertIn("Declared 9,800.00 EUR | Estimate 1,850.00 EUR", output)
        self.assertIn("Verify both dates and check whether the estimate belongs to this incident or to earlier repairs.",
                      output)
