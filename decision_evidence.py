"""Read policy, contract, and availability facts before the file-free arbitration stage."""

from collections import Counter
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from decision_integrity import seal_store
from evidence_store import EvidenceError, NumericToken, evidence_store, observation, validate_schema


CLAUSE_HEADING = re.compile(r"^##\s+Clause\s+(C-\d+)\s+-\s+(.+?)\s*$")
SVG_DESC = re.compile(r"<desc(?:\s[^<>]*?)?>([^<>]+)</desc>", re.DOTALL)
SVG_NAMESPACE = "http://www.w3.org/2000/svg"


def json_fragment(source, pointer):
    """Locate an exact JSON value by its pointer and retain its lexical spelling."""
    decoder = json.JSONDecoder()
    cursor = 0
    for component in pointer.split("/")[1:]:
        target = component.replace("~1", "/").replace("~0", "~")
        cursor = skip_space(source, cursor)
        container = source[cursor]
        cursor = skip_space(source, cursor + 1)
        index = 0
        while source[cursor] not in "]}":
            if container == "{":
                key, end = decoder.raw_decode(source, cursor)
                cursor = skip_space(source, skip_space(source, end) + 1)
            else:
                key = str(index)
            if key == target:
                break
            _, end = decoder.raw_decode(source, cursor)
            cursor = skip_space(source, end)
            if source[cursor] != ",":
                raise EvidenceError(f"JSON pointer was not found in the source: {pointer}")
            cursor = skip_space(source, cursor + 1)
            index += 1
        else:
            raise EvidenceError(f"JSON pointer was not found in the source: {pointer}")
    cursor = skip_space(source, cursor)
    _, end = decoder.raw_decode(source, cursor)
    return source[cursor:end]


def skip_space(text, offset):
    while offset < len(text) and text[offset] in " \t\r\n":
        offset += 1
    return offset


def read_original(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return stream.read()


def policy_observations(intake):
    for record in intake["policy_candidates"]:
        path, pointer = Path(record["source_path"]), record["source_pointer"]
        passage = json_fragment(read_original(path), pointer)
        if json.loads(passage) != record["data"]:
            raise EvidenceError(f"The policy changed after intake: {path}#{pointer}")
        value = json.loads(passage, parse_float=NumericToken, parse_int=NumericToken)
        yield observation("contract", str(path), path.name, "policy_candidate", value, passage,
                          {"json_pointer": pointer})


def contract_observations(path):
    lines = read_original(path).splitlines()
    seen = set()
    for index, line in enumerate(lines):
        heading = CLAUSE_HEADING.fullmatch(line)
        if not heading:
            continue
        identifier, title = heading.groups()
        if identifier in seen:
            raise EvidenceError(f"Duplicate clause identifier in {path}: {identifier}")
        seen.add(identifier)
        start = index + 1
        stop = next((pos for pos in range(start, len(lines)) if lines[pos].startswith("## ")), len(lines))
        while start < stop and not lines[start].strip():
            start += 1
        while start < stop and not lines[stop - 1].strip():
            stop -= 1
        if start == stop:
            raise EvidenceError(f"No passage was found for {identifier} in {path}.")
        passage = "\n".join(lines[start:stop])
        yield observation("contract", str(path), path.name, "contract_clause",
                          {"clause_id": identifier, "title": title}, passage,
                          {"heading_line": index + 1, "start_line": start + 1, "end_line": stop})


def illustration_observation(attachment):
    path = Path(attachment["path"])
    if path.stat().st_size > 1_000_000:
        return None
    text = read_original(path)
    if "<!DOCTYPE" in text:
        return None
    matches = list(SVG_DESC.finditer(text))
    if len(matches) != 1:
        return None
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return None
    description = root.find(f"{{{SVG_NAMESPACE}}}desc")
    if description is None or not description.text or list(description):
        return None
    match = matches[0]
    if description.text.strip() != ElementTree.fromstring(match[0]).text.strip():
        return None
    start = len(text[:match.start()].splitlines())
    if match.start() and text[match.start() - 1] not in "\r\n":
        start -= 1
    end = start + len(match[0].splitlines())
    return observation("image", str(path), attachment["reference"], "illustration_description",
                       description.text.strip(), match[0], {"start_line": start + 1, "end_line": end})


def document_status(attachment, document, scope_sources):
    file_format = attachment["actual_format"]
    expected = (
        attachment["declared_type"] in {"pdf", "document", "estimate"}
        or file_format in {"txt", "pdf"}
        or Path(attachment["reference"]).suffix.lower() in {".txt", ".pdf"}
        or attachment["path"] in scope_sources
    )
    if attachment["status"] == "missing":
        return "missing" if expected else "missing_optional", "The declared attachment is missing."
    if document is None:
        return "other_attachment", None
    selection = document["total_selection"]
    if selection["status"] in {"selected", "ambiguous"}:
        return selection["status"], selection.get("reason")
    if (document.get("issue") or any(page.get("issue") for page in document["pages"])
            or selection.get("unreadable_locations")):
        return "unreadable" if expected else "unreadable_image", selection["reason"]
    return "incomplete" if expected else "unclassified_image", selection["reason"]


def attachment_observation(intake, documentary):
    record = intake["declaration"]
    path = Path(record["source_path"])
    pointer = f"{record['source_pointer']}/attachments"
    passage = json_fragment(read_original(path), pointer)
    if json.loads(passage) != record["data"]["attachments"]:
        raise EvidenceError("The attachment list changed after intake.")
    documents = {document["source_ref"]: document for document in documentary["documents"]}
    scope_sources = {
        item["source_ref"] for item in documentary["evidences"]
        if item["attributes"]["field"] in {"estimate_repair_scope", "estimate_total_ttc", "estimate_date"}
    }
    items = []
    for attachment in intake["attachments"]:
        status, reason = document_status(attachment, documents.get(attachment["path"]), scope_sources)
        items.append({"reference": attachment["reference"], "source_ref": attachment["path"],
                      "actual_format": attachment["actual_format"], "status": status, "reason": reason})
    return observation("form", str(path), path.name, "attachment_inventory", items, passage,
                       {"json_pointer": pointer})


def prepare_decision_evidence(intake, contract_path):
    documentary = evidence_store(intake)
    source_evidence = list(documentary["evidences"])
    try:
        source_evidence.extend(policy_observations(intake))
        source_evidence.extend(contract_observations(contract_path))
        source_evidence.append(attachment_observation(intake, documentary))
        seen_images = set()
        for attachment in intake["attachments"]:
            if attachment["actual_format"] != "svg" or attachment["path"] in seen_images:
                continue
            seen_images.add(attachment["path"])
            illustration = illustration_observation(attachment)
            if illustration:
                source_evidence.append(illustration)
    except (OSError, ValueError, IndexError) as error:
        raise EvidenceError(f"Could not validate policy, clause, or attachment citations: {error}") from error
    duplicates = [key for key, count in Counter(obs["evidence_id"] for obs in source_evidence).items() if count > 1]
    if duplicates:
        raise EvidenceError(f"Duplicate source citations: {', '.join(duplicates)}")
    store = {
        "claim_id": documentary["claim_id"],
        "domain": documentary["domain"],
        "evidences": source_evidence,
        "fraud": documentary["fraud"],
        "consistency": {"status": "ambiguous", "issues": []},
    }
    validate_schema(store)
    return seal_store(store)
