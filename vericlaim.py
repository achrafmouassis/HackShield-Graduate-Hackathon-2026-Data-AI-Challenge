"""Validate an automobile claim and optionally extract cited document evidence."""

import argparse
import codecs
from datetime import date, datetime
import json
import math
import ntpath
from pathlib import Path, PureWindowsPath
import re
import stat
import sys


DEFAULT_DATASET = Path(__file__).resolve().parent / "data" / "synthetic-dataset"
REFERENCE_FILES = {"expected-results.json", "expected-evidence-store.json"}
SVG_ROOT = re.compile(rb"\s*(?:<\?xml[^>]*\?>\s*)?(?:<!--.*?-->\s*)*<svg(?=[\s>/])", re.DOTALL)
TEXT_CONTROL = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
FORMAT_SAMPLE_SIZE = 8192


class InputError(ValueError):
    """An invalid declaration, policy, or attachment reference."""


def input_path(path):
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError, ValueError) as error:
        raise InputError(f"Invalid input path {path}: {error}") from error
    if {path.name.lower(), resolved.name.lower()} & REFERENCE_FILES:
        raise InputError(f"Evaluation reference files cannot be used as inputs: {path}")
    return resolved


def finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite JSON number: {value}")
    return number


def read_json(path):
    try:
        with path.open(encoding="utf-8-sig") as stream:
            return json.load(stream, parse_float=finite_float, parse_constant=finite_float)
    except (ValueError, RecursionError) as error:
        raise InputError(f"Invalid JSON in {path}: {error}") from error
    except OSError as error:
        raise InputError(f"Cannot read JSON file {path}: {error.strerror}") from error


def require(value, kind, field):
    if not isinstance(value, kind) or (kind is str and not value.strip()):
        description = {str: "a non-empty string", dict: "an object", list: "an array"}
        raise InputError(f"{field} must be {description[kind]}.")
    return value


def validate_amount(value, field):
    if type(value) not in (int, float) or value < 0:
        raise InputError(f"{field} must be a non-negative finite number.")


def validate_date(value, field):
    try:
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise InputError(f"{field} must be a valid date in YYYY-MM-DD format.")


def validate_timestamp(value):
    pattern = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})"
    if isinstance(value, str) and re.fullmatch(pattern, value):
        try:
            datetime.fromisoformat(value)
            if value.endswith("Z") or (int(value[-5:-3]) < 24 and int(value[-2:]) < 60):
                return
        except ValueError:
            pass
    raise InputError("declared_at must be a valid ISO 8601 timestamp with a time zone.")


def source_record(path, pointer, data):
    return {"source_path": str(path), "source_pointer": pointer, "data": data}


def validate_policy_dates(policy, field, *, required):
    dates = []
    for key in ("effective_from", "effective_to"):
        if required or key in policy:
            dates.append(validate_date(policy.get(key), f"{field}/{key}"))
    if len(dates) == 2 and dates[1] < dates[0]:
        raise InputError(f"{field}/effective_to must be on or after effective_from.")


def find_policies(claim, declaration_path, pointer, dataset):
    if "policy" in claim:
        policy = require(claim["policy"], dict, "policy")
        policy_id = require(policy.get("policy_id"), str, "policy.policy_id")
        if "policy_id" in claim and claim["policy_id"] != policy_id:
            raise InputError("policy_id conflicts with policy.policy_id.")
        require(policy.get("coverage"), str, "policy.coverage")
        validate_amount(policy.get("deductible_eur"), "policy.deductible_eur")
        validate_policy_dates(policy, "policy", required=False)
        return [source_record(declaration_path, f"{pointer}/policy", policy)]

    policy_id = require(claim.get("policy_id"), str, "policy_id")
    path = input_path(dataset / "policies.json")
    policies = require(read_json(path), list, str(path))
    matches = []
    for index, value in enumerate(policies):
        policy = require(value, dict, f"{path}#/{index}")
        if require(policy.get("policy_id"), str, f"{path}#/{index}/policy_id") == policy_id:
            field = f"{path}#/{index}"
            validate_policy_dates(policy, field, required=True)
            for coverage in require(policy.get("coverage"), list, f"{field}/coverage"):
                require(coverage, str, f"{field}/coverage entry")
            validate_amount(policy.get("deductible_eur"), f"{field}/deductible_eur")
            matches.append(source_record(path, f"/{index}", policy))
    if not matches:
        raise InputError(f"Unknown policy_id {policy_id!r} in {path}.")
    return matches


def detect_format(sample):
    if sample.startswith(b"%PDF-"):
        return "pdf"
    if sample.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if sample.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if sample.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if sample.startswith(b"RIFF") and sample[8:12] == b"WEBP":
        return "webp"
    if sample.startswith(b"RIFF") and sample[8:12] == b"WAVE":
        return "wav"
    if sample.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"

    prefix = sample[:FORMAT_SAMPLE_SIZE]
    if SVG_ROOT.match(prefix.removeprefix(codecs.BOM_UTF8)):
        return "svg"
    if prefix and not TEXT_CONTROL.search(prefix):
        try:
            decoder = codecs.getincrementaldecoder("utf-8-sig")()
            if decoder.decode(prefix, final=len(sample) <= FORMAT_SAMPLE_SIZE):
                return "txt"
        except UnicodeDecodeError:
            pass
    return "unknown"


def inventory_attachment(entry, base, pointer):
    declared_type = None
    if isinstance(entry, dict):
        declared_type = require(entry.get("type"), str, f"{pointer}/type")
        reference = require(entry.get("path"), str, f"{pointer}/path")
    else:
        reference = require(entry, str, pointer)

    # Use the same relative-path rules for copied dossiers on Windows and Unix.
    relative = PureWindowsPath(reference)
    if (relative.anchor or not relative.parts or relative.name == ".."
            or ntpath.isreserved(reference) or reference.endswith(("/", "\\"))):
        raise InputError(f"Invalid attachment reference at {pointer}: {reference!r}. Expected a relative file path.")
    path = input_path(base / reference.replace("\\", "/"))
    actual_format = None
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise InputError(f"Attachment at {pointer} must be a regular file: {path}")
        with path.open("rb") as stream:
            actual_format = detect_format(stream.read(FORMAT_SAMPLE_SIZE + 1))
        status = "present"
    except FileNotFoundError:
        status = "missing"
    except OSError as error:
        raise InputError(f"Cannot read attachment at {pointer}: {path}: {error.strerror}") from error
    return {
        "source_pointer": pointer,
        "reference": reference,
        "path": str(path),
        "declared_type": declared_type,
        "actual_format": actual_format,
        "status": status,
    }


def ingest(*, dataset=DEFAULT_DATASET, folder=None, claim_id=None):
    if (folder is None) == (claim_id is None):
        raise InputError("Supply exactly one of folder or claim_id.")
    if folder is None:
        path = input_path(dataset / "claims.json")
        claims = require(read_json(path), list, str(path))
        matches = []
        for index, value in enumerate(claims):
            claim = require(value, dict, f"{path}#/{index}")
            if require(claim.get("claim_id"), str, f"{path}#/{index}/claim_id") == claim_id:
                matches.append((index, claim))
        if not matches:
            raise InputError(f"Unknown claim_id {claim_id!r} in {path}.")
        if len(matches) > 1:
            raise InputError(f"Duplicate claim_id {claim_id!r} in {path}.")
        index, claim = matches[0]
        pointer = f"/{index}"
    else:
        path = input_path(folder / "claim.json")
        claim = require(read_json(path), dict, str(path))
        pointer = ""

    identifier = require(claim.get("claim_id"), str, "claim_id")
    domain = claim.get("domain", "auto")
    if domain != "auto":
        raise InputError("domain must be 'auto'.")
    incident = require(claim.get("incident"), dict, "incident")
    validate_date(incident.get("date"), "incident.date")
    require(incident.get("description"), str, "incident.description")
    if "declared_at" in claim:
        validate_timestamp(claim["declared_at"])
    amount_fields = [
        (record["estimated_amount_eur"], field)
        for record, field in ((claim, "estimated_amount_eur"), (incident, "incident.estimated_amount_eur"))
        if "estimated_amount_eur" in record
    ]
    if not amount_fields:
        raise InputError("Missing estimated_amount_eur in the declaration or incident.")
    for amount, field in amount_fields:
        validate_amount(amount, field)
    policies = find_policies(claim, path, pointer, dataset)
    entries = require(claim.get("attachments"), list, "attachments")
    attachments = [
        inventory_attachment(entry, path.parent, f"{pointer}/attachments/{index}")
        for index, entry in enumerate(entries)
    ]
    return {
        "claim_id": identifier,
        "domain": domain,
        "declaration": source_record(path, pointer, claim),
        "policy_candidates": policies,
        "attachments": attachments,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--folder", type=Path, help="Folder containing claim.json.")
    source.add_argument("--claim-id", help="Select a claim from the synthetic dataset.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET,
                        help="Folder containing the claim and policy catalog files.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--evidence-store", action="store_true", help="Extract and validate an EvidenceStore.")
    mode.add_argument("--validate-evidence", type=Path, metavar="FILE",
                      help="Validate a saved EvidenceStore against the original dossier.")
    mode.add_argument("--decide", action="store_true",
                      help="Assess coverage and risk from a source-verified EvidenceStore.")
    parser.add_argument("--contract", type=Path,
                        help="Contract Markdown to use with --decide (defaults to the supplied synthetic contract).")
    parser.add_argument("--crop-evidence", nargs=2, metavar=("EVIDENCE_ID", "OUTPUT_PNG"),
                        help="Save the OCR citation region while validating a saved EvidenceStore.")
    args = parser.parse_args()
    if args.crop_evidence and not args.validate_evidence:
        parser.error("--crop-evidence requires --validate-evidence.")
    if args.contract and not args.decide:
        parser.error("--contract requires --decide.")
    try:
        result = ingest(dataset=args.dataset, folder=args.folder, claim_id=args.claim_id)
        if args.evidence_store or args.validate_evidence:
            result = run_evidence_mode(result, args.validate_evidence, args.crop_evidence)
        elif args.decide:
            contract = args.contract or DEFAULT_DATASET / "contracts" / "auto-policy-synthetic.md"
            result = run_decision_mode(result, input_path(contract))
    except InputError as error:
        parser.exit(2, f"Error: {error}\n")
    print(json.dumps(result, indent=2))


def run_evidence_mode(intake, validate_path, crop):
    try:
        from document_reader import crop_ocr_region
        from evidence_store import EvidenceError, evidence_store
    except ImportError as error:
        raise InputError("Evidence dependencies are unavailable. Install requirements.txt.") from error
    try:
        if validate_path is None:
            return evidence_store(intake)
        store = evidence_store(intake, supplied=read_json(input_path(validate_path)))
        if crop:
            identifier, output = crop
            evidence = next((fact for fact in store["evidences"] if fact["evidence_id"] == identifier), None)
            if evidence is None or evidence["attributes"]["location"].get("method") != "ocr":
                raise InputError(f"No verified OCR citation found for {identifier}.")
            image = crop_ocr_region(evidence["source_ref"], evidence["attributes"]["location"])
            with Path(output).open("xb") as stream:
                image.save(stream, format="PNG")
        return store
    except (EvidenceError, OSError) as error:
        raise InputError(str(error)) from error


def run_decision_mode(intake, contract):
    try:
        from arbitration import ArbitrationError, arbitrate
        from decision_evidence import prepare_decision_evidence
        from evidence_store import EvidenceError, validate_schema
    except ImportError as error:
        raise InputError("Decision dependencies are unavailable. Install requirements.txt.") from error
    try:
        store = prepare_decision_evidence(intake, contract)
        result = arbitrate(store)
        store["fraud"] = {
            "score": result["fraud_score"],
            "signals": [signal["rule"] for signal in result["fraud_signals"]],
            "details": result["fraud_signals"],
            "risk_level": result["fraud_risk"],
        }
        store["consistency"] = {
            "status": "inconsistent" if result["fraud_signals"] else
            "ambiguous" if result["needs_human_review"] else "consistent",
            "issues": [item["reason"] for item in result["review_requests"]],
        }
        validate_schema(store)
        return {**result, "evidence_store": store}
    except (EvidenceError, ArbitrationError) as error:
        raise InputError(str(error)) from error


if __name__ == "__main__":
    main()
