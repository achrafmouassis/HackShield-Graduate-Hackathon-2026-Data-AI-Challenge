"""Exercise the evidence CLI against the official source and generated documents."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image
from reportlab.pdfgen import canvas

from tests.document_fixtures import SCAN_TOTAL, TEXT_TOTAL, make_documents


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "vericlaim.py"


def facts_by_field(store):
    return {fact["attributes"]["field"]: fact for fact in store["evidences"]}


class DocumentEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.fixtures = {path.name: path for path, *_ in make_documents(cls.work)}

    def cli(self, *args, env=None):
        return subprocess.run(
            [sys.executable, str(CLI), *map(str, args)], cwd=ROOT, capture_output=True,
            encoding="utf-8", timeout=65, env=env,
        )

    def extract(self, *args):
        result = self.cli(*args, "--evidence-store")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def dossier(self, *attachments):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.work))).resolve()
        claim = {
            "claim_id": "JURY-DOC-EXAMPLE",
            "incident": {"date": "2026-11-17", "description": "Parking collision."},
            "policy_id": "POL-SYN-AUTO-001",
            "estimated_amount_eur": 1850,
            "vehicle": {"make": "Orbit", "model": "VC-TEST"},
            "attachments": [f"../{attachment.name}" for attachment in attachments],
        }
        (folder / "claim.json").write_text(json.dumps(claim), encoding="utf-8")
        return folder

    def validate_tampering(self, folder, store, message):
        saved = folder / "evidence.json"
        saved.write_text(json.dumps(store), encoding="utf-8")
        result = self.cli("--folder", folder, "--validate-evidence", saved)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn(message, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_official_txt_line_and_stable_id(self):
        output = self.extract("--claim-id", "CLM-SYN-001")
        facts = facts_by_field(output)
        total = facts["estimate_total_ttc"]
        self.assertEqual(total["attributes"]["location"], {"page": 1, "line": 5, "method": "txt"})
        self.assertEqual(total["attributes"]["original_passage"], "Montant total TTC: 1850 EUR")
        self.assertEqual(total["attributes"]["value"], {"amount": "1850", "currency": "EUR"})
        self.assertEqual(facts["estimate_date"]["attributes"]["value"], "2026-11-18")
        self.assertEqual(facts["estimate_vehicle"]["attributes"]["value"], "modele fictif VC-01")
        self.assertEqual(facts["damage_nature"]["attributes"]["value"], "collision")
        other = self.extract("--claim-id", "CLM-SYN-001")
        self.assertEqual(facts_by_field(other)["estimate_total_ttc"]["evidence_id"], total["evidence_id"])

    def test_native_pdf_has_page_and_separate_financial_fields(self):
        folder = self.dossier(self.fixtures["native.pdf"])
        output = self.extract("--folder", folder)
        facts = facts_by_field(output)
        total = facts["estimate_total_ttc"]["attributes"]
        self.assertEqual(total["location"]["page"], 2)
        self.assertEqual(total["original_passage"], TEXT_TOTAL)
        self.assertEqual(total["value"], {"amount": "1234.56", "currency": "EUR"})
        for kind, amount in (("subtotal_ht", "1000.00"), ("tax", "234.56"),
                             ("deposit", "150.00"), ("balance", "1084.56")):
            self.assertEqual(facts[f"estimate_{kind}"]["attributes"]["value"]["amount"], amount)
        self.assertEqual(facts["declared_amount"]["attributes"]["value"]["amount"], "1850")
        self.assertEqual(output["consistency"]["status"], "inconsistent")
        self.assertEqual(facts["vehicle"]["attributes"]["value"], "VC-TEST")

    def test_english_tax_included_total_keeps_native_page_and_original_line(self):
        path = self.work / "english.pdf"
        passage = "Total tax included: 2,634.72 EUR"
        pdf = canvas.Canvas(str(path))
        pdf.drawString(70, 700, "Subtotal: EUR 2,200.00")
        pdf.drawString(70, 680, "VAT: EUR 434.72")
        pdf.showPage()
        pdf.drawString(70, 650, "Deposit: EUR 180.00")
        pdf.drawString(70, 630, passage)
        pdf.save()
        folder = self.dossier(path)
        output = self.extract("--folder", folder)
        facts = facts_by_field(output)
        total = facts["estimate_total_ttc"]["attributes"]
        self.assertEqual(total["value"], {"amount": "2634.72", "currency": "EUR"})
        self.assertEqual(total["original_passage"], passage)
        self.assertEqual(total["location"], {"page": 2, "line": 2, "method": "pdf_text"})
        for field in ("estimate_subtotal_ht", "estimate_tax", "estimate_deposit"):
            self.assertIn(field, facts)
        total["location"]["line"] = 1
        self.validate_tampering(folder, output, "cited passage does not support the field and value")

    def test_tax_inclusive_text_layout_and_negative_tax_wording(self):
        path = self.work / "english.txt"
        negative = ("Total tax not included: EUR 6,900.00\n"
                    "Total excluding tax: EUR 6,900.00\n"
                    "Grand Total excluding tax: EUR 6,900.00\n")
        path.write_text(negative, encoding="utf-8")
        folder = self.dossier(path)
        self.assertNotIn("estimate_total_ttc", facts_by_field(self.extract("--folder", folder)))
        passage = "Tax-inclusive total = GBP 7,123.09"
        path.write_text("\n" + negative + passage, encoding="utf-8")
        total = facts_by_field(self.extract("--folder", folder))["estimate_total_ttc"]["attributes"]
        self.assertEqual(total["value"], {"amount": "7123.09", "currency": "GBP"})
        self.assertEqual(total["original_passage"], passage)
        self.assertEqual(total["location"], {"page": 1, "line": 5, "method": "txt"})

    def test_real_scanned_pdf_with_verified_crop(self):
        folder = self.dossier(self.fixtures["scan.pdf"])
        output = self.extract("--folder", folder)
        total = facts_by_field(output)["estimate_total_ttc"]
        self.assertEqual(total["attributes"]["original_passage"], SCAN_TOTAL)
        self.assertEqual(total["attributes"]["value"], {"amount": "2510.45", "currency": "EUR"})
        location = total["attributes"]["location"]
        self.assertEqual((location["method"], location["page"], location["render_dpi"]), ("ocr", 1, 200))
        self.assertGreater(total["attributes"]["ocr_confidence"], 60)
        left, top, right, bottom = location["bbox"]
        self.assertTrue(0 <= left < right <= location["pixel_size"][0])
        self.assertTrue(0 <= top < bottom <= location["pixel_size"][1])
        saved, crop = folder / "evidence.json", folder / "region.png"
        saved.write_text(json.dumps(output), encoding="utf-8")
        result = self.cli("--folder", folder, "--validate-evidence", saved, "--crop-evidence",
                          total["evidence_id"], crop)
        self.assertEqual(result.returncode, 0, result.stderr)
        with Image.open(crop) as region:
            self.assertEqual(region.size, (right - left, bottom - top))
            self.assertLess(region.convert("L").getextrema()[0], 100)

    def test_raster_estimate_uses_original_pixel_coordinates(self):
        folder = self.dossier(self.work / "scan-image.png")
        output = self.extract("--folder", folder)
        total = facts_by_field(output)["estimate_total_ttc"]
        self.assertEqual(total["source_type"], "image")
        self.assertEqual(total["attributes"]["value"], {"amount": "2510.45", "currency": "EUR"})
        self.assertEqual(total["attributes"]["location"]["pixel_size"], [1100, 800])

    def test_unreadable_raster_abstains_and_keeps_form_observations(self):
        attachment = self.work / "blank.png"
        Image.new("RGB", (1100, 800), "white").save(attachment)
        folder = self.dossier(attachment)
        output = self.extract("--folder", folder)
        self.assertNotIn("estimate_total_ttc", facts_by_field(output))
        self.assertIn("declared_amount", facts_by_field(output))
        document = output["documents"][0]
        self.assertEqual(document["pages"][0]["method"], "ocr")
        self.assertEqual(document["total_selection"]["status"], "abstained")
        self.assertEqual(output["consistency"]["status"], "ambiguous")

    def test_unavailable_ocr_preserves_native_document_and_flags_scan(self):
        folder = self.dossier(self.fixtures["native.pdf"], self.fixtures["scan.pdf"])
        environment = dict(os.environ, VERICLAIM_TESSERACT=str(folder / "missing-tesseract"))
        result = self.cli("--folder", folder, "--evidence-store", env=environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        output = json.loads(result.stdout)
        total = facts_by_field(output)["estimate_total_ttc"]["attributes"]
        self.assertEqual(total["location"]["method"], "pdf_text")
        self.assertEqual(output["documents"][1]["total_selection"]["status"], "abstained")
        self.assertIn("Tesseract could not complete OCR", output["documents"][1]["pages"][0]["issue"])

    def test_rejects_a_fictitious_page(self):
        folder = self.dossier(self.fixtures["native.pdf"])
        output = self.extract("--folder", folder)
        total = facts_by_field(output)["estimate_total_ttc"]
        total["attributes"]["location"]["page"] = 99
        self.validate_tampering(folder, output, "citation page does not exist")

    def test_rejects_real_subtotal_and_wrong_total_value(self):
        folder = self.dossier(self.fixtures["native.pdf"])
        output = self.extract("--folder", folder)
        facts = facts_by_field(output)
        total = facts["estimate_total_ttc"]["attributes"]
        original_location = total["location"]
        original_passage = total["original_passage"]
        subtotal = facts["estimate_subtotal_ht"]["attributes"]
        total.update(location=subtotal["location"], original_passage=subtotal["original_passage"],
                     value=subtotal["value"])
        self.validate_tampering(folder, output, "cited passage does not support the field and value")
        total.update(location=original_location, original_passage=original_passage)
        self.validate_tampering(folder, output, "cited passage does not support the field and value")

    def test_two_plausible_totals_are_retained_without_selection(self):
        path = self.work / "conflicting.txt"
        path.write_text("Total TTC: 1\u202f234,56 EUR\n\nGrand Total: EUR 1,235.56\n", encoding="utf-8")
        folder = self.dossier(path)
        output = self.extract("--folder", folder)
        decision = output["documents"][0]["total_selection"]
        self.assertEqual(decision["status"], "ambiguous")
        self.assertNotIn("estimate_total_ttc", facts_by_field(output))
        self.assertEqual(
            [item["attributes"]["value"]["amount"] for item in decision["candidates"]],
            ["1234.56", "1235.56"],
        )
        self.assertEqual(output["documents"][0]["pages"][0]["lines"][1], {"line": 2, "text": ""})

    def test_json_schema_is_checked_before_content(self):
        folder = self.dossier(self.fixtures["native.pdf"])
        output = self.extract("--folder", folder)
        output["fraud"]["score"] = "invalid"
        self.validate_tampering(folder, output, "Invalid EvidenceStore JSON at $.fraud.score")
