"""Build schema-valid observations and verify their citations against source readings."""

from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from document_facts import TOTAL_LABEL, decimal_string, line_facts, plain_text
from document_reader import DOCUMENT_FORMATS, IMAGE_FORMATS, read_document


SCHEMA_PATH = Path(__file__).resolve().parent / "contracts" / "evidence-store.schema.json"
MIN_OCR_CONFIDENCE = 60
TOTAL_FIELD = "estimate_total_ttc"
GENERATE = object()
FIELD_LABELS = {
    "incident_date": "Declared incident date",
    "damage_nature": "Declared incident type",
    "damage_description": "Declared damage description",
    "declared_amount": "Declared repair estimate",
    "policy_id": "Declared policy identifier",
    "vehicle": "Declared vehicle",
    "estimate_total_ttc": "Tax-inclusive estimate total",
    "estimate_subtotal_ht": "Estimate subtotal before tax",
    "estimate_tax": "Estimate tax",
    "estimate_deposit": "Estimate deposit",
    "estimate_balance": "Estimate balance",
    "estimate_date": "Estimate date",
    "estimate_role": "Purpose stated on the estimate",
    "estimate_vehicle": "Vehicle recorded on the estimate",
    "estimate_repair_scope": "Repair scope recorded on the estimate",
    "estimate_additional_fee": "Additional estimate fee with inclusion unverified",
    "estimate_included_fee": "Additional estimate fee labelled as included",
    "declared_repair_scope": "Declared repair scope",
    "declared_policy_version": "Declared policy version",
    "policy_candidate": "Policy record for the declared identifier",
    "contract_clause": "Clause in the supplied contract",
    "attachment_inventory": "Declared attachments and observed availability",
    "illustration_description": "Description embedded in the submitted SVG illustration",
}


class EvidenceError(ValueError):
    """The EvidenceStore or one of its sources failed validation."""


class NumericToken(str):
    """Keep a form number's JSON spelling for a lossless passage and Decimal input."""


def observation(source_type, path, logical_reference, field, value, passage, location, ocr_confidence=None):
    identity = json.dumps([source_type, logical_reference, field, location], sort_keys=True)
    digest = sha256(identity.encode("utf-8")).hexdigest()[:24]
    attributes = {"field": field, "value": value, "original_passage": passage, "location": location}
    if ocr_confidence is not None:
        attributes["ocr_confidence"] = ocr_confidence
    return {
        "evidence_id": f"ev-{digest}",
        "source_type": source_type,
        "source_ref": path,
        "claim": FIELD_LABELS[field],
        "confidence": ocr_confidence / 100 if ocr_confidence is not None else 1.0,
        "attributes": attributes,
    }


def form_observations(intake):
    source = intake["declaration"]
    path, base = source["source_path"], source["source_pointer"]
    with Path(path).open(encoding="utf-8-sig") as stream:
        data = json.load(stream, parse_float=NumericToken, parse_int=NumericToken)
    claim = data if not base else data[int(base[1:])]
    incident = claim["incident"]
    policy = claim.get("policy", {})
    fields = [
        ("/incident/date", "incident_date", incident["date"]),
        ("/incident/type", "damage_nature", incident.get("type")),
        ("/incident/description", "damage_description", incident["description"]),
        ("/policy_id", "policy_id", claim.get("policy_id")),
        ("/policy/policy_id", "policy_id", policy.get("policy_id")),
        ("/policy_version", "declared_policy_version", claim.get("policy_version")),
        ("/policy/version", "declared_policy_version", policy.get("version")),
    ]
    for prefix, record in (("", claim), ("/incident", incident)):
        fields.append((f"{prefix}/estimated_amount_eur", "declared_amount", record.get("estimated_amount_eur")))
        fields.append((f"{prefix}/repair_scope", "declared_repair_scope", record.get("repair_scope")))
        for key in ("vehicle_id", "vin", "registration"):
            fields.append((f"{prefix}/{key}", "vehicle", record.get(key)))
        vehicle = record.get("vehicle")
        if isinstance(vehicle, dict):
            for name, value in vehicle.items():
                escaped = name.replace("~", "~0").replace("/", "~1")
                fields.append((f"{prefix}/vehicle/{escaped}", "vehicle", value))
        else:
            fields.append((f"{prefix}/vehicle", "vehicle", vehicle))

    facts = []
    for pointer, field, passage in fields:
        if not isinstance(passage, str) or not passage.strip():
            continue
        value = passage
        if field == "declared_amount":
            value = {"amount": decimal_string(Decimal(passage)), "currency": "EUR"}
        facts.append(observation("form", path, Path(path).name, field, value, passage,
                                 {"json_pointer": base + pointer}))
    return facts


def document_observation(document, page, line, field, value):
    location = {"page": page["page"], "line": line["line"], "method": page["method"]}
    confidence = None
    if page["method"] == "ocr":
        location.update(bbox=line["bbox"], pixel_size=page["pixel_size"])
        if "render_dpi" in page:
            location["render_dpi"] = page["render_dpi"]
        confidence = line["ocr_confidence"]
    source_type = "image" if document["format"] in IMAGE_FORMATS else "pdf"
    return observation(source_type, document["source_ref"], document["reference"], field,
                       value, line["text"], location, confidence)


def document_facts(document):
    """Return supported observations and an explicit total selection state."""
    facts, totals, unreadable_totals = [], [], []
    for page in document["pages"]:
        for line in page["lines"]:
            parsed = line_facts(line["text"])
            weak = page["method"] == "ocr" and (
                line["ocr_confidence"] is None or line["ocr_confidence"] < MIN_OCR_CONFIDENCE
            )
            for field, value in parsed:
                candidate = document_observation(document, page, line, field, value)
                if field == TOTAL_FIELD:
                    totals.append(candidate)
                elif not weak:
                    facts.append(candidate)
            if TOTAL_LABEL.match(plain_text(line["text"])) and (not parsed or weak):
                unreadable_totals.append({"page": page["page"], "line": line["line"]})
    keys = {(Decimal(value["amount"]), value["currency"])
            for candidate in totals if (value := candidate["attributes"]["value"])}
    has_unreadable_page = any(page.get("issue") for page in document["pages"])
    selection = {"status": "selected", "candidates": totals}
    if len(keys) > 1:
        selection.update(status="ambiguous", reason="Conflicting labelled tax-inclusive totals.")
    elif unreadable_totals:
        selection.update(status="abstained", reason="A labelled total is unreadable or has weak OCR confidence.",
                         unreadable_locations=unreadable_totals)
    elif document.get("issue") or has_unreadable_page:
        selection.update(status="abstained", reason="Part or all of the document could not be read.")
    elif not totals:
        selection.update(status="abstained", reason="No explicitly labelled tax-inclusive total was read.")
    elif any(currency is None for _, currency in keys):
        selection.update(status="abstained", reason="No unambiguous currency is attached to the labelled total.")
    else:
        selected = max(totals, key=lambda candidate: candidate["confidence"])
        selection["evidence_id"] = selected["evidence_id"]
        facts.append(selected)
    return facts, selection


def read_attachments(intake):
    documents = []
    seen = set()
    for attachment in intake["attachments"]:
        if attachment["path"] in seen:
            continue
        seen.add(attachment["path"])
        if attachment["status"] == "missing":
            documents.append({"source_ref": attachment["path"], "reference": attachment["reference"],
                              "format": None, "pages": [], "issue": "Attachment is missing."})
        elif (attachment["actual_format"] in DOCUMENT_FORMATS
              or attachment["declared_type"] in ("pdf", "document", "estimate")
              or attachment["actual_format"] == "unknown"):
            document = read_document(attachment["path"], attachment["actual_format"])
            document["reference"] = attachment["reference"]
            documents.append(document)
    return documents


def validate_schema(store):
    try:
        with SCHEMA_PATH.open(encoding="utf-8") as stream:
            validator = Draft202012Validator(json.load(stream))
        error = next(validator.iter_errors(store), None)
    except (OSError, ValueError) as error:
        raise EvidenceError(f"Cannot load the EvidenceStore schema: {error}") from error
    if error:
        raise EvidenceError(f"Invalid EvidenceStore JSON at {error.json_path}: {error.message}")


def check_citations(store, intake, forms, documents, supported):
    """Validate source membership, location, raw passage, and semantic support."""
    validate_schema(store)
    if store["claim_id"] != intake["claim_id"]:
        raise EvidenceError("EvidenceStore claim_id does not match the supplied declaration.")

    sources = {document["source_ref"]: document for document in documents}
    dossier_paths = {intake["declaration"]["source_path"], *sources}
    form_locations = {fact["attributes"]["location"]["json_pointer"]: fact for fact in forms}
    supported_by_id = {fact["evidence_id"]: fact for fact in supported}
    seen = set()
    for evidence in store["evidences"]:
        identifier = evidence["evidence_id"]
        source = evidence.get("source_ref")
        attributes = evidence.get("attributes", {})
        location = attributes.get("location")
        if identifier in seen:
            raise EvidenceError(f"Duplicate evidence ID {identifier}.")
        seen.add(identifier)
        if (not isinstance(location, dict) or not isinstance(source, str)
                or source not in dossier_paths or not Path(source).is_file()):
            raise EvidenceError(f"{identifier} citation has no existing source file or location.")
        if evidence["source_type"] == "form":
            pointer = location.get("json_pointer")
            if (source != intake["declaration"]["source_path"] or not isinstance(pointer, str)
                    or pointer not in form_locations):
                raise EvidenceError(f"{identifier} citation does not identify a supported form field.")
            passage = form_locations[pointer]["attributes"]["original_passage"]
        else:
            if source not in sources:
                raise EvidenceError(f"{identifier} citation does not identify a piece in this dossier.")
            page = next((item for item in sources[source]["pages"]
                         if type(location.get("page")) is int and item["page"] == location["page"]), None)
            if page is None:
                raise EvidenceError(f"{identifier} citation page does not exist in the source piece.")
            line = next((item for item in page["lines"]
                         if type(location.get("line")) is int and item["line"] == location["line"]), None)
            if line is None:
                raise EvidenceError(f"{identifier} citation line does not exist on the source page.")
            passage = line["text"]
            if (attributes.get("field"), attributes.get("value")) not in line_facts(passage):
                raise EvidenceError(f"{identifier} cited passage does not support the field and value.")
        if attributes.get("original_passage") != passage:
            raise EvidenceError(f"{identifier} quoted passage does not match the source.")
        if evidence != supported_by_id.get(identifier):
            raise EvidenceError(f"{identifier} citation attributes do not match the verified observation.")


def evidence_store(intake, supplied=GENERATE):
    try:
        forms = form_observations(intake)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        raise EvidenceError(f"Could not re-read the declaration for citations: {error}") from error
    documents = read_attachments(intake)
    facts = list(forms)
    issues = []
    for document in documents:
        observed, selection = document_facts(document)
        facts.extend(observed)
        document["total_selection"] = selection
        if selection["status"] != "selected":
            issues.append(f"{document['reference']}: {selection['reason']}")
    amounts = {(Decimal(value["amount"]), value["currency"])
               for fact in facts if fact["attributes"]["field"] in {"declared_amount", TOTAL_FIELD}
               if (value := fact["attributes"]["value"])}
    mismatch = len(amounts) > 1
    if mismatch:
        issues.append("The cited repair totals or currencies differ across observations.")
    generated = {
        "claim_id": intake["claim_id"],
        "domain": "auto",
        "evidences": facts,
        "documents": documents,
        "fraud": {"score": 0, "signals": [], "status": "not_assessed"},
        "consistency": {"status": "inconsistent" if mismatch else "ambiguous" if issues or not documents
                        else "consistent", "issues": issues},
    }
    if not documents:
        issues.append("No document was available for estimate extraction.")
    store = generated if supplied is GENERATE else supplied
    check_citations(store, intake, forms, documents, facts)
    if supplied is not GENERATE and store != generated:
        raise EvidenceError("EvidenceStore content does not match the source-backed extraction.")
    return store
