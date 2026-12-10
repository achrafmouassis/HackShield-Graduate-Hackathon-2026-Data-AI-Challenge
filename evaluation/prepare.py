"""Materialize labelled synthetic cases and freeze inputs before using the engine."""

from copy import deepcopy
from decimal import Decimal
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import os
import subprocess
import sys
from datetime import datetime, timezone

from reportlab.pdfgen import canvas

from document_reader import tesseract_path


ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "evaluation" / "holdout_plan.json"
KIT = ROOT / "data" / "synthetic-dataset"
ENGINE = (
    "vericlaim.py", "arbitration.py", "claim_assessment.py", "decision_evidence.py", "decision_integrity.py",
    "evidence_store.py", "document_facts.py", "document_reader.py", "contracts/evidence-store.schema.json",
    "data/synthetic-dataset/claims.json", "data/synthetic-dataset/policies.json",
    "data/synthetic-dataset/contracts/auto-policy-synthetic.md", "data/sample-claim/repair-estimate.txt",
    "data/sample-claim/damage-left-side.svg", "data/sample-claim/damage-front-bumper.svg", "requirements.txt",
)


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def merge(base, edits):
    result = deepcopy(base)
    for key, value in edits.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = value
    return result


def quote_lines(specification):
    vat = Decimal(specification["amount"]) - Decimal(specification["subtotal"])
    details = [
        "SYNTHETIC GARAGE ESTIMATE",
        f"Estimate date: {specification['date']}",
        f"VIN: {specification['vehicle']}",
        f"Repair scope: {specification['scope']}",
        specification["subtotal_line"],
        f"VAT: {vat:.2f} EUR",
    ]
    details.extend(specification[key] for key in ("fee_line", "note") if key in specification)
    return (details, ["SETTLEMENT", "Deposit: 180.00 EUR", specification["total_line"]])


def render_quote(path, specification):
    page = canvas.Canvas(str(path), invariant=1)
    for lines in quote_lines(specification):
        text = page.beginText(72, 730)
        text.setFont("Helvetica", 14)
        text.textLines(lines)
        page.drawText(text)
        page.showPage()
    page.save()


def runtime():
    executable = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                                capture_output=True, text=True).stdout.strip()
    ocr = tesseract_path()
    engine = subprocess.run([ocr, "--version"], capture_output=True, text=True,
                            check=True, timeout=20).stdout.splitlines()[0] if ocr else None
    return {
        "git_head": executable, "python": platform.python_version(), "os": platform.platform(),
        "packages": {package: version(package) for package in ("pypdfium2", "Pillow", "jsonschema", "reportlab")},
        "ocr": {"executable": ocr, "version": engine, "tessdata": os.environ.get("TESSDATA_PREFIX")},
        "configuration": {"CUDA_VISIBLE_DEVICES": "-1", "VERICLAIM_OCR_LANG": "eng",
                          "decision_mode": "--decide", "photo": "disabled"},
    }


def digests(paths, base):
    return {path.relative_to(base).as_posix(): sha(path) for path in sorted(paths)}


def prepare(output):
    output.mkdir(parents=True, exist_ok=False)
    plan = read(PLAN)
    inputs = output / "inputs"
    catalog = inputs / "dataset"
    catalog.mkdir(parents=True)
    write(catalog / "policies.json", [plan["policy"]])
    write(output / "frozen-plan.json", plan)
    write(output / "official-labels.json", read(KIT / "expected-results.json"))
    for case in plan["reserved"]:
        folder = inputs / case["name"]
        folder.mkdir()
        claim = merge(plan["declaration"], case.get("claim", {}))
        claim["attachments"] = [{"type": "estimate", "path": "estimate-a.pdf"}]
        target = folder / "estimate-a.pdf"
        material = case.get("material", "readable")
        if material == "readable":
            render_quote(target, merge(plan["quote"], case.get("quote", {})))
        elif material == "unreadable":
            target.write_bytes(b"%PDF-1.7\nSynthetic truncated estimate, no readable pages.\n")
        if "extra" in case:
            claim["attachments"].append({"type": case["extra"].get("attachment_type", "estimate"),
                                         "path": "estimate-b.pdf"})
            render_quote(folder / "estimate-b.pdf", merge(plan["quote"], case["extra"]))
        write(folder / "claim.json", claim)
    locked_artifacts = [*inputs.rglob("*"), output / "frozen-plan.json", output / "official-labels.json"]
    freeze = {
        "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime": runtime(),
        "engine": digests((ROOT / filename for filename in ENGINE), ROOT),
        "label_source_sha256": sha(PLAN),
        "frozen_artifacts": digests((path for path in locked_artifacts if path.is_file()), output),
    }
    write(output / "freeze.json", freeze)
    print(f"Frozen {len(plan['reserved'])} reserved cases before inference at {output}.")


def verify_freeze(output):
    freeze = read(output / "freeze.json")
    if freeze["runtime"] != runtime():
        raise ValueError("The runtime differs from the frozen configuration. Prepare a new output directory.")
    if freeze["engine"] != digests((ROOT / filename for filename in ENGINE), ROOT):
        raise ValueError("Product code or kit inputs changed after the evaluation freeze.")
    if freeze["label_source_sha256"] != sha(PLAN):
        raise ValueError("The source label plan changed after the evaluation freeze.")
    for filename, expected in freeze["frozen_artifacts"].items():
        if expected != sha(output / filename):
            raise ValueError(f"Frozen input or annotation changed: {filename}.")
    return freeze
