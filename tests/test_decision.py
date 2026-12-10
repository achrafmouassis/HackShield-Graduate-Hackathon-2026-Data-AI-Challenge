"""Official assertions, policy selection, and file-free arbitration regressions."""

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from arbitration import ArbitrationError, arbitrate
from decision_evidence import prepare_decision_evidence
from vericlaim import DEFAULT_DATASET, ingest


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = DEFAULT_DATASET / "contracts" / "auto-policy-synthetic.md"
DEMO = ROOT / "data" / "sample-claim"


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.expected = {case["claim_id"]: case for case in json.loads(
            (DEFAULT_DATASET / "expected-results.json").read_text(encoding="utf-8")
        )}
        cls.official_claims = json.loads((DEFAULT_DATASET / "claims.json").read_text(encoding="utf-8"))
        cls.official_policies = json.loads((DEFAULT_DATASET / "policies.json").read_text(encoding="utf-8"))

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "vericlaim.py"), *map(str, args)],
                              cwd=self.work, capture_output=True, encoding="utf-8", timeout=65)

    def decide(self, *args):
        process = self.cli(*args, "--decide")
        self.assertEqual(process.returncode, 0, process.stderr)
        output = json.loads(process.stdout)
        self.assertGreaterEqual(output["fraud_score"], 0)
        self.assertLessEqual(output["fraud_score"], 1)
        facts = {fact["evidence_id"]: fact for fact in output["evidence_store"]["evidences"]}
        self.assertTrue(output["citations"])
        self.assertLessEqual(set(output["citations"]), set(facts))
        self.assertNotIn("documents", output["evidence_store"])
        for clause in output["clauses"]:
            contract = facts[clause["clause_evidence_id"]]
            self.assertEqual(contract["attributes"]["value"]["clause_id"], clause["clause_id"])
            self.assertEqual(contract["attributes"]["original_passage"], clause["passage"])
            for condition in clause["conditions"]:
                self.assertTrue(condition["evidence_ids"])
                self.assertLessEqual(set(condition["evidence_ids"]), set(facts))
        return output

    def official_case(self, identifier):
        output = self.decide("--claim-id", identifier)
        label = self.expected[identifier]
        for key in ("coverage_decision", "route", "fraud_risk"):
            self.assertEqual(output[key], label[key])
        self.assertEqual([clause["clause_id"] for clause in output["clauses"]], label["required_citations"])
        return output

    def dossier(self):
        claim = copy.deepcopy(self.official_claims[0])
        folder = self.work / "claim folder"
        folder.mkdir()
        claim["attachments"] = [Path(reference).name for reference in claim["attachments"]]
        for filename in claim["attachments"]:
            shutil.copyfile(DEMO / filename, folder / filename)
        self.save_claim(folder, claim)
        return folder, claim

    def save_claim(self, folder, claim):
        (folder / "claim.json").write_text(json.dumps(claim), encoding="utf-8")

    def dataset(self, records):
        directory = self.work / "policies"
        directory.mkdir()
        (directory / "policies.json").write_text(json.dumps(records), encoding="utf-8")
        return directory

    def test_official_001_coverage_and_payment(self):
        output = self.official_case("CLM-SYN-001")
        self.assertEqual(output["payment"], {"currency": "EUR", "eligible_base": "1850",
                                             "deductible": "300", "payment": "1550"})

    def test_official_002_requests_missing_itemized_estimate(self):
        output = self.official_case("CLM-SYN-002")
        self.assertEqual(output["fraud_score"], 0)
        self.assertFalse(output["fraud_signals"])
        self.assertIn("itemized repair estimate", output["review_requests"][0]["reason"])

    def test_official_003_cites_dates_and_independently_reports_amounts(self):
        output = self.official_case("CLM-SYN-003")
        comparison = output["estimate_checks"][0]
        self.assertEqual(comparison["incident_date"], "2026-11-25")
        self.assertEqual(comparison["estimate_date"], "2026-11-18")
        self.assertEqual(comparison["declared_amounts"], [{"amount": "9800", "currency": "EUR"}])
        self.assertEqual(comparison["estimate_total"], {"amount": "1850", "currency": "EUR"})
        self.assertEqual(comparison["amount_comparison"], "not_comparable")
        self.assertEqual(output["fraud_score"], 0.75)
        self.assertEqual([signal["rule"] for signal in output["fraud_signals"]], ["estimate_predates_incident"])
        self.assertIn("earlier repairs", output["fraud_signals"][0]["verification_requested"])

    def test_official_004_cites_mechanical_failure_without_collision(self):
        output = self.official_case("CLM-SYN-004")
        by_id = {fact["evidence_id"]: fact for fact in output["evidence_store"]["evidences"]}
        exclusion = output["clauses"][0]
        original_passages = [by_id[key]["attributes"]["original_passage"]
                             for key in exclusion["conditions"][0]["evidence_ids"]]
        self.assertIn("Engine failure without a collision.", original_passages)
        self.assertIsNone(output["payment"])

    def test_historical_estimate_keeps_its_own_date_and_citations_after_renaming(self):
        folder, claim = self.dossier()
        original = folder / "repair-estimate.txt"
        history = folder / "supplement.txt"
        passage = "Historical repair quote attached for history only. A separate estimate covers the current incident."
        history.write_text(original.read_text(encoding="utf-8").replace("2026-11-18", "2026-10-05")
                           + "\n" + passage, encoding="utf-8")
        claim["attachments"].append(history.name)
        self.save_claim(folder, claim)
        output = self.decide("--folder", folder)
        self.assertEqual((output["coverage_decision"], output["route"], output["fraud_score"]),
                         ("undetermined", "human_review", 0))
        self.assertEqual({row["estimate_date"] for row in output["estimate_checks"]},
                         {"2026-11-18", "2026-10-05"})
        request = next(item for item in output["review_requests"] if "historical reference" in item["reason"])
        self.assertIn(history.name, request["reason"])
        facts = [fact for fact in output["evidence_store"]["evidences"]
                 if fact["evidence_id"] in request["evidence_ids"] and Path(fact["source_ref"]) == history]
        self.assertIn(passage, [fact["attributes"]["original_passage"] for fact in facts])
        self.assertIn("2026-10-05", [fact["attributes"]["value"] for fact in facts])
        for old, new in ((original, "work.txt"), (history, "quote.txt")):
            old.rename(folder / new)
            claim["attachments"][claim["attachments"].index(old.name)] = new
        claim["attachments"].reverse()
        self.save_claim(folder, claim)
        reordered = self.decide("--folder", folder)
        for key in ("coverage_decision", "route", "fraud_score", "fraud_signals", "payment"):
            self.assertEqual(reordered[key], output[key])

    def test_ambiguous_role_is_cited_and_requires_document_specific_review(self):
        folder, _ = self.dossier()
        estimate = folder / "repair-estimate.txt"
        text = estimate.read_text(encoding="utf-8")
        role = "\nQuote purpose: Historical or current repairs\n"
        estimate.write_text(text + role, encoding="utf-8")
        output = self.decide("--folder", folder)
        self.assertEqual(output["route"], "human_review")
        self.assertEqual(output["estimate_checks"][0]["estimate_role"], "uncertain")
        self.assertIn(estimate.name, output["review_requests"][0]["reason"])
        estimate.write_text(text.replace("2026-11-18", "2026-11-02") + role, encoding="utf-8")
        output = self.decide("--folder", folder)
        self.assertEqual((output["route"], output["fraud_score"]), ("fraud_review", 0.75))
        signal = output["fraud_signals"][0]
        self.assertIn("Confirm the purpose", signal["verification_requested"])

    def test_other_piece_and_keyword_do_not_explain_an_earlier_quote(self):
        folder, claim = self.dossier()
        main = folder / "repair-estimate.txt"
        main.write_text(main.read_text(encoding="utf-8").replace("2026-11-18", "2026-11-02")
                        + "\nPrevious deposit checked against the archive.\n", encoding="utf-8")
        note = folder / "context.txt"
        note.write_text("Historical repair estimate attached for history only.\n", encoding="utf-8")
        claim["attachments"].append(note.name)
        self.save_claim(folder, claim)
        output = self.decide("--folder", folder)
        self.assertEqual((output["route"], output["fraud_score"]), ("fraud_review", 0.75))
        self.assertEqual(output["fraud_signals"][0]["rule"], "estimate_predates_incident")
        by_id = {fact["evidence_id"]: fact for fact in output["evidence_store"]["evidences"]}
        self.assertNotIn(note, {Path(by_id[key]["source_ref"]) for key in output["fraud_signals"][0]["evidence_ids"]})

    def test_changing_only_claim_id_preserves_business_decision(self):
        folder, _ = self.dossier()
        first = self.decide("--folder", folder)
        path = folder / "claim.json"
        original = path.read_bytes()
        self.assertEqual(original.count(b'"CLM-SYN-001"'), 1)
        path.write_bytes(original.replace(b'"CLM-SYN-001"', b'"JURY-RENAMED-2056"'))
        second = self.decide("--folder", folder)
        self.assertNotEqual(first["claim_id"], second["claim_id"])
        for result in (first, second):
            del result["claim_id"], result["evidence_store"]
        self.assertEqual(first, second)

    def test_changing_only_repair_context_changes_the_decision(self):
        folder, claim = self.dossier()
        first = self.decide("--folder", folder)
        claim["incident"]["description"] = "Rear impact while parking."
        self.save_claim(folder, claim)
        second = self.decide("--folder", folder)
        self.assertEqual(first["claim_id"], second["claim_id"])
        self.assertEqual((first["coverage_decision"], first["route"]), ("covered", "automatic"))
        self.assertEqual((second["coverage_decision"], second["route"]), ("undetermined", "human_review"))
        self.assertIn("repair scope", second["review_requests"][0]["reason"])

    def test_expired_policy_has_a_cited_date_condition(self):
        folder, _ = self.dossier()
        policy = dict(self.official_policies[0], effective_to="2026-11-16")
        output = self.decide("--folder", folder, "--dataset", self.dataset([policy]))
        self.assertEqual(output["coverage_decision"], "not_covered")
        self.assertEqual(output["policy_selection"]["status"], "outside_period")
        self.assertEqual(output["clauses"][0]["status"], "conditions_not_met")

    def test_two_concurrent_versions_then_explicit_version_selection(self):
        folder, claim = self.dossier()
        first = dict(self.official_policies[0], version="2026.1")
        second = dict(first, version="2026.2", deductible_eur=450)
        data = self.dataset([first, second])
        output = self.decide("--folder", folder, "--dataset", data)
        self.assertEqual(output["route"], "human_review")
        self.assertEqual(output["policy_selection"]["status"], "multiple_plausible_versions")
        self.assertIsNone(output["policy_selection"]["selected_evidence_id"])
        claim["policy_version"] = "2026.2"
        self.save_claim(folder, claim)
        selected = self.decide("--folder", folder, "--dataset", data)
        self.assertEqual(selected["payment"]["deductible"], "450")
        self.assertEqual([row["version_status"] for row in selected["policy_selection"]["candidates"]],
                         ["mismatch", "matched"])

    def test_vehicle_identity_resolves_competing_policy_records(self):
        folder, claim = self.dossier()
        claim["vehicle"] = {"vin": "SYNTHETIC-VIN-A"}
        self.save_claim(folder, claim)
        with (folder / "repair-estimate.txt").open("a", encoding="utf-8") as stream:
            stream.write("\nVIN: SYNTHETIC-VIN-A\n")
        first = dict(self.official_policies[0], vehicle={"vin": "SYNTHETIC-VIN-A"})
        second = dict(first, vehicle={"vin": "SYNTHETIC-VIN-B"}, deductible_eur=450)
        output = self.decide("--folder", folder, "--dataset", self.dataset([first, second]))
        self.assertEqual(output["coverage_decision"], "covered")
        self.assertEqual([row["vehicle_status"] for row in output["policy_selection"]["candidates"]],
                         ["matched", "mismatch"])

    def test_arbitration_works_after_raw_sources_are_removed(self):
        folder, _ = self.dossier()
        data = self.dataset([self.official_policies[0]])
        contract = self.work / "contract.md"
        shutil.copyfile(CONTRACT, contract)
        store = prepare_decision_evidence(ingest(folder=folder, dataset=data), contract)
        before = arbitrate(store)
        unavailable = self.work / "unavailable"
        unavailable.mkdir()
        for source in (folder, data, contract):
            source.rename(unavailable / source.name)
            self.assertFalse(source.exists())
        with (patch("builtins.open", side_effect=AssertionError("The arbiter tried to open a file.")),
              patch("io.open", side_effect=AssertionError("The arbiter tried to open a file.")),
              patch("os.open", side_effect=AssertionError("The arbiter tried to open a file.")),
              patch("pathlib.Path.stat", side_effect=AssertionError("The arbiter tried to inspect a path."))):
            self.assertEqual(arbitrate(store), before)
        self.assertEqual(before["coverage_decision"], "covered")

    def test_arbitration_rejects_nonexistent_citation_and_mutated_passage(self):
        folder, _ = self.dossier()
        store = prepare_decision_evidence(ingest(folder=folder), CONTRACT)
        forged = copy.deepcopy(store)
        forged["fraud"]["details"] = [{"evidence_ids": ["ev-never-observed"]}]
        with self.assertRaisesRegex(ArbitrationError, "Unknown evidence citation"):
            arbitrate(forged)
        forged = copy.deepcopy(store)
        forged["evidences"][0]["attributes"]["original_passage"] = "2027-01-01"
        with self.assertRaisesRegex(ArbitrationError, "changed after validation"):
            arbitrate(forged)

    def test_arbitration_rejects_out_of_range_score(self):
        folder, _ = self.dossier()
        store = prepare_decision_evidence(ingest(folder=folder), CONTRACT)
        for invalid in (-0.01, 1.01):
            with self.subTest(score=invalid):
                store["fraud"]["score"] = invalid
                with self.assertRaisesRegex(ArbitrationError, "must be a number between 0 and 1"):
                    arbitrate(store)

    def test_changed_contract_passage_blocks_automatic_decision(self):
        folder, _ = self.dossier()
        contract = self.work / "altered.md"
        original = CONTRACT.read_text(encoding="utf-8")
        contract.write_text(original.replace("Collision damage is covered", "Collision damage is excluded"),
                            encoding="utf-8")
        result = self.cli("--folder", folder, "--decide", "--contract", contract)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("does not match the implemented rule", result.stderr)

    def test_missing_and_unreadable_estimates_are_distinct(self):
        folder, _ = self.dossier()
        quote = folder / "repair-estimate.txt"
        quote.unlink()
        missing = self.decide("--folder", folder)
        self.assertIn("missing repair estimate repair-estimate.txt", missing["review_requests"][0]["reason"])
        quote.write_bytes(b"%PDF-1.7\ninvalid PDF content\n")
        unreadable = self.decide("--folder", folder)
        self.assertIn("readable copy of repair-estimate.txt", unreadable["review_requests"][0]["reason"])
        for output in (missing, unreadable):
            self.assertEqual((output["fraud_risk"], output["fraud_score"]), ("unknown", 0))

    def test_multiple_estimates_with_incomparable_fees_are_not_added(self):
        folder, claim = self.dossier()
        original = (folder / "repair-estimate.txt").read_text(encoding="utf-8")
        other = folder / "alternate.txt"
        other.write_text(original.replace("1850 EUR", "2100 EUR") + "\nAdditional fee: 125 EUR\n",
                         encoding="utf-8")
        claim["attachments"].append(other.name)
        self.save_claim(folder, claim)
        decision = self.decide("--folder", folder)
        self.assertEqual(decision["route"], "human_review")
        self.assertIsNone(decision["payment"])
        self.assertIn("applicable estimate", decision["review_requests"][0]["reason"])
        alternate = next(item for item in decision["estimate_checks"] if item["source_ref"].endswith(other.name))
        self.assertEqual(alternate["additional_fees"][0]["amount"], {"amount": "125", "currency": "EUR"})

    def test_comparable_amount_discrepancy_is_counted_once_across_estimates(self):
        folder, claim = self.dossier()
        claim["repair_scope"] = "aile avant gauche et portiere avant gauche"
        claim["vehicle"] = {"vin": "SYNTHETIC-VIN-A"}
        claim["estimated_amount_eur"] = 4200
        path = folder / "repair-estimate.txt"
        text = path.read_text(encoding="utf-8") + "\nVIN: SYNTHETIC-VIN-A\n"
        path.write_text(text, encoding="utf-8")
        other = folder / "alternate.txt"
        other.write_text(text.replace("1850 EUR", "1950 EUR"), encoding="utf-8")
        claim["attachments"].append(other.name)
        self.save_claim(folder, claim)
        decision = self.decide("--folder", folder)
        self.assertEqual(decision["route"], "fraud_review")
        self.assertEqual(decision["fraud_score"], 0.65)
        self.assertEqual([signal["rule"] for signal in decision["fraud_signals"]],
                         ["material_comparable_amount_difference"])
        self.assertEqual([item["amount_comparison"] for item in decision["estimate_checks"]],
                         ["material_difference", "material_difference"])

    def test_a_different_currency_is_never_compared_as_a_nominal_amount(self):
        folder, claim = self.dossier()
        claim["repair_scope"] = "aile avant gauche et portiere avant gauche"
        claim["vehicle"] = {"vin": "SYNTHETIC-VIN-A"}
        claim["estimated_amount_eur"] = 4200
        self.save_claim(folder, claim)
        path = folder / "repair-estimate.txt"
        quote = path.read_text(encoding="utf-8") + "\nVIN: SYNTHETIC-VIN-A\n"
        path.write_text(quote.replace("1850 EUR", "1850 GBP"), encoding="utf-8")
        decision = self.decide("--folder", folder)
        self.assertEqual(decision["route"], "human_review")
        self.assertEqual(decision["fraud_score"], 0)
        comparison = decision["estimate_checks"][0]
        self.assertEqual(comparison["amount_comparison"], "not_comparable")
        self.assertIn("The currencies are different or unverified.", comparison["amount_comparison_reasons"])
        self.assertNotIn("absolute_gap", comparison)
