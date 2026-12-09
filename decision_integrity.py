"""Verify the source-validation handoff without opening any dossier files."""

from hashlib import sha256
import json


class ArbitrationError(ValueError):
    """Decision inputs are invalid or have an unresolved citation."""


def fingerprint(store):
    payload = {key: store[key] for key in ("claim_id", "domain", "evidences")}
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=True, allow_nan=False).encode("utf-8")).hexdigest()


def seal_store(store):
    store["validation"] = {"status": "source_verified", "fingerprint": fingerprint(store)}
    return store


def evidence_ids(facts):
    return list(dict.fromkeys(fact["evidence_id"] for fact in facts if fact is not None))


def check_references(citations, index):
    if not isinstance(citations, list) or not citations:
        raise ArbitrationError("A conclusion has no evidence citations.")
    for identifier in citations:
        if not isinstance(identifier, str) or identifier not in index:
            raise ArbitrationError(f"Unknown evidence citation: {identifier!r}.")


def validated_index(store):
    if not isinstance(store, dict) or not store.get("claim_id") or store.get("domain") != "auto":
        raise ArbitrationError("A valid automobile EvidenceStore is required.")
    validation = store.get("validation")
    facts = store.get("evidences")
    if not isinstance(validation, dict) or validation.get("status") != "source_verified" or not isinstance(facts, list):
        raise ArbitrationError("The EvidenceStore must pass source validation before arbitration.")
    fraud = store.get("fraud")
    score = fraud.get("score") if isinstance(fraud, dict) else None
    if type(score) not in (int, float) or not 0 <= score <= 1:
        raise ArbitrationError("The EvidenceStore fraud score must be a number between 0 and 1.")
    index = {}
    for fact in facts:
        if not isinstance(fact, dict) or not isinstance(fact.get("evidence_id"), str):
            raise ArbitrationError("A source-verified observation is missing its evidence ID.")
        identifier = fact["evidence_id"]
        if identifier in index:
            raise ArbitrationError(f"Duplicate evidence citation: {identifier}.")
        index[identifier] = fact
    details = fraud.get("details", [])
    if not isinstance(details, list):
        raise ArbitrationError("The EvidenceStore fraud signal details must be a list.")
    for signal in details:
        if not isinstance(signal, dict):
            raise ArbitrationError("The EvidenceStore contains an invalid fraud signal.")
        check_references(signal.get("evidence_ids"), index)
    try:
        unchanged = validation.get("fingerprint") == fingerprint(store)
    except (TypeError, ValueError, KeyError):
        unchanged = False
    if not unchanged:
        raise ArbitrationError("The source-verified evidence or its citations changed after validation.")
    return index
