"""Audit provenance and frozen factual requirements independently of the engine rules."""

from contextlib import closing
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
from pathlib import Path

import pypdfium2 as pdfium


@lru_cache(maxsize=64)
def pdf_lines(path, number):
    with closing(pdfium.PdfDocument(path)) as pdf:
        if not 1 <= number <= len(pdf):
            raise IndexError(number)
        with closing(pdf[number - 1]) as page, closing(page.get_textpage()) as text_page:
            return text_page.get_text_bounded().splitlines()


def pointer_value(source, pointer):
    value = json.loads(source.read_text(encoding="utf-8-sig"), parse_int=str, parse_float=str)
    for part in pointer.split("/")[1:]:
        key = part.replace("~1", "/").replace("~0", "~")
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


def audit_location(fact):
    attributes = fact["attributes"]
    location, quote = attributes["location"], attributes["original_passage"]
    path = Path(fact["source_ref"])
    if not path.is_file():
        return False, False
    try:
        if "json_pointer" in location:
            raw = pointer_value(path, location["json_pointer"])
            if isinstance(raw, (dict, list)):
                authentic = json.loads(quote, parse_int=str, parse_float=str) == raw
            else:
                authentic = raw == quote
            return True, authentic
        if "start_line" in location:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
            start, end = location["start_line"], location["end_line"]
            located = 1 <= start <= end <= len(lines)
            passage = "\n".join(lines[start-1:end])
            return located, located and (quote in passage if path.suffix.lower() == ".svg" else quote == passage)
        if location["method"] == "txt":
            if location["page"] != 1:
                return False, False
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        elif location["method"] == "pdf_text":
            lines = pdf_lines(path, location["page"])
        else:
            return False, False
        number = location["line"]
        return 1 <= number <= len(lines), 1 <= number <= len(lines) and lines[number-1] == quote
    except (OSError, ValueError, KeyError, IndexError, TypeError, pdfium.PdfiumError):
        return False, False


def matches(value, required, name=""):
    if isinstance(required, dict):
        return isinstance(value, dict) and all(key in value and matches(value[key], expected, key)
                                               for key, expected in required.items())
    if isinstance(required, list):
        if not isinstance(value, list):
            return False
        if name == "attachment_inventory" and not required:
            return all(item.get("status") != "selected" for item in value)
        return all(any(matches(item, expected) for item in value) for expected in required)
    if name in {"amount", "deductible_eur"}:
        try:
            return Decimal(value) == Decimal(required)
        except (InvalidOperation, TypeError):
            return False
    return value == required


def audit_links(result):
    index = {fact["evidence_id"]: fact for fact in result["evidence_store"]["evidences"]}
    links = {}
    for identifier in dict.fromkeys(result["citations"]):
        fact = index.get(identifier)
        located, authentic = audit_location(fact) if fact else (False, False)
        links[identifier] = {"evidence_exists": fact is not None, "locator_exists": located,
                             "original_passage_matches": authentic}
    return index, links


def audit_support(result, references, index, links):
    clauses = {clause["clause_id"]: clause for clause in result["clauses"]}
    signals = {signal["rule"]: signal for signal in result["fraud_signals"]}
    rows = []
    for reference in references:
        target = reference["target"]
        ids, text = [], ""
        rule_valid = True
        if target in clauses:
            clause = clauses[target]
            citation = clause.get("clause_evidence_id")
            fact = index.get(citation)
            rule_valid = bool(links.get(citation, {}).get("original_passage_matches") and fact
                              and clause["passage"] == fact["attributes"]["original_passage"]
                              and fact["attributes"]["value"]["clause_id"] == target)
            text = " ".join(item["reason"] for item in clause["conditions"])
            ids = [identifier for item in clause["conditions"] for identifier in item["evidence_ids"]]
        elif target in signals:
            item = signals[target]
            ids = item["evidence_ids"]
            text = item["verification_requested"]
        facts = {}
        for field, required in reference["facts"].items():
            facts[field] = [identifier for identifier in dict.fromkeys(ids)
                            if links.get(identifier, {}).get("original_passage_matches")
                            and index[identifier]["attributes"]["field"] == field
                            and matches(index[identifier]["attributes"]["value"], required, field)]
        request = reference.get("request")
        payment = reference.get("payment")
        supported = bool(ids and rule_valid and all(facts.values())
                         and (not request or request.casefold() in text.casefold())
                         and (payment is None or result["eligible_amount_eur"] == payment))
        rows.append({"target": target, "requirements": reference, "matched_evidence_ids": facts,
                     "supported": supported})
    return rows
