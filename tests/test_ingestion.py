"""Regression checks through the public CLI."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "vericlaim.py"
SAMPLE = ROOT / "data" / "sample-claim"
DATASET = ROOT / "data" / "synthetic-dataset"


class IngestionTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        self.workspace = Path(workspace).resolve()

    def run_cli(self, *args, cwd=ROOT):
        return subprocess.run(
            [sys.executable, str(CLI), *map(str, args)], cwd=cwd, capture_output=True,
            encoding="utf-8", errors="replace", timeout=15,
        )

    def read_output(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        output = json.loads(result.stdout)
        self.assertNotIn("decision", output)
        return output

    def assert_input_error(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("Error: "), result.stderr)
        self.assertIn(message, result.stderr)

    def copy_sample(self):
        folder = self.workspace / "external claim"
        shutil.copytree(SAMPLE, folder, ignore=shutil.ignore_patterns("expected-evidence-store.json"))
        return folder

    def test_official_claim_has_policy_and_two_attachments(self):
        output = self.read_output(self.run_cli("--claim-id", "CLM-SYN-001"))
        self.assertEqual(output["claim_id"], "CLM-SYN-001")
        self.assertEqual(output["declaration"]["source_pointer"], "/0")
        self.assertEqual(len(output["policy_candidates"]), 1)
        policy = output["policy_candidates"][0]
        self.assertEqual(policy["data"]["policy_id"], "POL-SYN-AUTO-001")
        self.assertEqual(Path(policy["source_path"]), DATASET / "policies.json")
        self.assertEqual(policy["source_pointer"], "/0")
        self.assertEqual(
            [(Path(piece["path"]), piece["actual_format"], piece["status"], piece["declared_type"])
             for piece in output["attachments"]],
            [(SAMPLE / "damage-left-side.svg", "svg", "present", None),
             (SAMPLE / "repair-estimate.txt", "txt", "present", None)],
        )

    def test_demo_keeps_declared_pdf_and_actual_txt(self):
        output = self.read_output(self.run_cli("--folder", "data/sample-claim"))
        self.assertEqual(output["claim_id"], "CLM-DEMO-001")
        self.assertEqual(output["policy_candidates"][0]["data"]["policy_id"], "POL-SYN-001")
        self.assertEqual(output["policy_candidates"][0]["source_pointer"], "/policy")
        self.assertEqual([piece["status"] for piece in output["attachments"]], ["present"] * 4)
        estimate = output["attachments"][3]
        self.assertEqual((estimate["declared_type"], estimate["actual_format"]), ("pdf", "txt"))

    def test_external_copy_with_only_claim_id_changed(self):
        folder = self.copy_sample()
        path = folder / "claim.json"
        original = path.read_bytes()
        self.assertEqual(original.count(b'"CLM-DEMO-001"'), 1)
        path.write_bytes(original.replace(b'"CLM-DEMO-001"', b'"JURY-UNSEEN-781"'))
        output = self.read_output(self.run_cli("--folder", folder))
        self.assertEqual(output["claim_id"], "JURY-UNSEEN-781")
        self.assertEqual(Path(output["declaration"]["source_path"]), path)
        self.assertEqual(len(output["attachments"]), 4)
        self.assertTrue(all(piece["status"] == "present" for piece in output["attachments"]))

    def test_missing_attachment_lists_exact_path_and_keeps_other_pieces(self):
        folder = self.copy_sample()
        missing = folder / "repair-estimate.txt"
        missing.unlink()
        output = self.read_output(self.run_cli("--folder", folder))
        current = [piece for piece in output["attachments"] if piece["status"] == "missing"]
        self.assertEqual([Path(piece["path"]) for piece in current], [missing])
        self.assertEqual(current[0]["reference"], "repair-estimate.txt")
        self.assertIsNone(current[0]["actual_format"])
        self.assertEqual(sum(piece["status"] == "present" for piece in output["attachments"]), 3)

    def test_invalid_json_has_message_and_exit_code(self):
        path = self.workspace / "claim.json"
        path.write_text('{"claim_id":', encoding="utf-8")
        self.assert_input_error(self.run_cli("--folder", self.workspace), f"Invalid JSON in {path}")

    def test_cli_works_from_unrelated_directory(self):
        official = self.read_output(self.run_cli("--claim-id", "CLM-SYN-001", cwd=self.workspace))
        self.assertEqual(Path(official["attachments"][0]["path"]), SAMPLE / "damage-left-side.svg")
        folder = self.copy_sample()
        external = self.read_output(self.run_cli("--folder", folder.name, cwd=self.workspace))
        self.assertEqual(Path(external["attachments"][0]["path"]), folder / "damage-left-side.svg")

    def test_validates_required_fields_dates_amounts_and_references(self):
        folder = self.copy_sample()
        path = folder / "claim.json"
        original = path.read_bytes()
        for old, new, message in (
            (b'"CLM-DEMO-001"', b'null', "claim_id must be a non-empty string"),
            (b'2026-11-17', b'2026-02-30', "incident.date must be a valid date"),
            (b'09:30:00Z', b'25:30:00Z', "declared_at must be a valid ISO 8601 timestamp"),
            (b'1850', b'true', "estimated_amount_eur must be a non-negative finite number"),
            (b'1850', b'1e400', "Non-finite JSON number"),
            (b'repair-estimate.txt', b'https://example.invalid/file', "Invalid attachment reference"),
            (b'repair-estimate.txt', b'NUL.txt', "Invalid attachment reference"),
            (b'repair-estimate.txt', b'expected-results.json', "Evaluation reference files cannot be used"),
        ):
            with self.subTest(message=message):
                path.write_bytes(original.replace(old, new, 1))
                self.assert_input_error(self.run_cli("--folder", folder), message)

    def test_external_catalog_style_declaration_resolves_its_own_paths(self):
        folder = self.copy_sample()
        claim = json.loads((DATASET / "claims.json").read_text(encoding="utf-8"))[0]
        claim.update(claim_id="JURY-CATALOG-782", attachments=["repair-estimate.txt"])
        path = folder / "claim.json"
        path.write_text(json.dumps(claim), encoding="utf-8")
        output = self.read_output(self.run_cli("--folder", folder))
        self.assertEqual(output["policy_candidates"][0]["data"]["policy_id"], "POL-SYN-AUTO-001")
        self.assertEqual(Path(output["attachments"][0]["path"]), folder / "repair-estimate.txt")
        claim["policy_id"] = "UNKNOWN-POLICY"
        path.write_text(json.dumps(claim), encoding="utf-8")
        self.assert_input_error(self.run_cli("--folder", folder), "Unknown policy_id 'UNKNOWN-POLICY'")


if __name__ == "__main__":
    unittest.main()
