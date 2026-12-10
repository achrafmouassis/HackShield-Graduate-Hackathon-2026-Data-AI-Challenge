"""Generate raw run outputs and measure a frozen independent evaluation."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from evaluation.audit import audit_links, audit_support, matches
from evaluation.prepare import ROOT, merge, prepare, read, sha, verify_freeze, write


KIT_QUOTE = ROOT / "data/sample-claim/repair-estimate.txt"
DOCUMENT = ROOT / "vericlaim.py"


def execute(directory, name, arguments, environment):
    started = perf_counter()
    process = subprocess.run([sys.executable, str(DOCUMENT), *arguments], cwd=ROOT, env=environment,
                             capture_output=True, encoding="utf-8", timeout=120)
    elapsed_ms = (perf_counter() - started) * 1000
    stem = directory / name
    stem.with_suffix(".stdout.json").write_text(process.stdout, encoding="utf-8")
    stem.with_suffix(".stderr.txt").write_text(process.stderr, encoding="utf-8")
    return {"command": [sys.executable, str(DOCUMENT), *arguments], "exit_code": process.returncode,
            "elapsed_ms": elapsed_ms, "stdout": stem.with_suffix(".stdout.json").name,
            "stderr": stem.with_suffix(".stderr.txt").name,
            "data": json.loads(process.stdout) if process.returncode == 0 else None}


def known_pdf_fields(spec):
    fields = [
        ("estimate_total_ttc", {"amount": spec["amount"], "currency": "EUR"}, 2, spec["total_line"]),
        ("estimate_date", spec["date"], 1, f"Estimate date: {spec['date']}"),
        ("estimate_vehicle", spec["vehicle"], 1, f"VIN: {spec['vehicle']}"),
        ("estimate_repair_scope", spec["scope"], 1, f"Repair scope: {spec['scope']}"),
    ]
    if "fee" in spec:
        fields.append(("estimate_additional_fee", {"amount": spec["fee"], "currency": "EUR"},
                       1, spec["fee_line"]))
    return fields


def known_txt_fields():
    return [
        ("estimate_total_ttc", {"amount": "1850", "currency": "EUR"}, 1, "Montant total TTC: 1850 EUR"),
        ("estimate_date", "2026-11-18", 1, "Date du devis: 2026-11-18"),
        ("estimate_vehicle", "modele fictif VC-01", 1, "Vehicule: modele fictif VC-01"),
        ("estimate_repair_scope", "aile avant gauche et portiere avant gauche", 1,
         "Zone: aile avant gauche et portiere avant gauche"),
    ]


def add_extraction(audits, path, fields, decision):
    digest = sha(path)
    if digest in audits:
        return
    facts = [fact["attributes"] for fact in decision["evidence_store"]["evidences"]
             if Path(fact["source_ref"]) == path]
    checks = []
    for field, expected, page, quote in fields:
        present = [fact for fact in facts if fact["field"] == field]
        good = any(matches(fact["value"], expected) and fact["location"]["page"] == page
                   and fact["original_passage"] == quote for fact in present)
        checks.append({"field": field, "expected": expected, "page": page, "expected_passage": quote,
                       "outcome": "correct" if good else "wrong" if present else "missing",
                       "observed": present})
    audits[digest] = {"source": str(path), "checks": checks}


def payment_checks(plan):
    return [
        {"target": "C-01", "facts": {"incident_date": plan["declaration"]["incident"]["date"],
                                   "estimate_repair_scope": plan["quote"]["scope"]}},
        {"target": "C-05", "facts": {"estimate_total_ttc": {"amount": plan["quote"]["amount"], "currency": "EUR"},
                                    "policy_candidate": {"deductible_eur": str(plan["policy"]["deductible_eur"])}},
         "payment": "2384.47"},
    ]


def collect_decision(run, name, expected, rationale, supporting):
    record = {"name": name, "expected": dict(zip(("coverage", "route", "risk"), expected, strict=True)),
              "rationale": rationale, "execution": {key: value for key, value in run.items() if key != "data"}}
    if run["data"] is None:
        record.update(actual={}, links={}, support=[{"target": item["target"], "supported": False}
                                                    for item in supporting])
        return record
    decision = run["data"]
    index, links = audit_links(decision)
    record.update(actual={"coverage": decision["coverage_decision"], "route": decision["route"],
                          "risk": decision["fraud_risk"], "fraud_score": decision["fraud_score"],
                          "payment_eur": decision["eligible_amount_eur"]},
                  links=links, support=audit_support(decision, supporting, index, links))
    return record


def run_official(output, plan, env):
    directory = output / "official"
    directory.mkdir()
    rows, extraction = [], {}
    for label in read(output / "official-labels.json"):
        name = label["claim_id"]
        run = execute(directory, name, ["--claim-id", name, "--decide"], env)
        expected = [label["coverage_decision"], label["route"], label["fraud_risk"]]
        rows.append(collect_decision(run, name, expected, "Official kit routing labels.",
                                     plan["official_support"][name]))
        if run["data"] and any(Path(item["source_ref"]) == KIT_QUOTE
                               for item in run["data"]["evidence_store"]["evidences"]):
            add_extraction(extraction, KIT_QUOTE, known_txt_fields(), run["data"])
    return rows, extraction


def audit_tampering(case, arguments, directory, env):
    name = case["name"]
    original = execute(directory, name + "-original", [*arguments, "--evidence-store"], env)
    evidence = original["data"]
    if evidence is None:
        raise ValueError(f"Could not prepare evidence for {name}.")
    facts = {item["attributes"]["field"]: item["attributes"] for item in evidence["evidences"]}
    total = facts["estimate_total_ttc"]
    if case["audit"] == "false_page":
        total["location"]["page"] = 9
    else:
        subtotal = facts["estimate_subtotal_ht"]
        for key in ("location", "original_passage", "value"):
            total[key] = subtotal[key]
    target = directory / (name + "-tampered.json")
    write(target, evidence)
    validation = execute(directory, name, [*arguments, "--validate-evidence", str(target)], env)
    stderr = (directory / validation["stderr"]).read_text(encoding="utf-8")
    passed = validation["exit_code"] == case["expected_exit"] and case["expected_error"] in stderr
    return {"name": name, "passed": passed, "reason": case["reason"],
            "original_extraction": original["elapsed_ms"], "validation": {
                key: value for key, value in validation.items() if key != "data"}}


def run_reserved(output, plan, env):
    directory = output / "reserved"
    directory.mkdir()
    rows, audits, extraction = [], [], {}
    for case in plan["reserved"]:
        name = case["name"]
        folder = output / "inputs" / name
        arguments = ["--folder", str(folder), "--dataset", str(output / "inputs" / "dataset")]
        if "audit" in case:
            audits.append(audit_tampering(case, arguments, directory, env))
            continue
        run = execute(directory, name, [*arguments, "--decide"], env)
        supporting = payment_checks(plan) if case.get("support") == "payment" else case["checks"]
        rows.append(collect_decision(run, name, case["expected"], case["reason"], supporting))
        if run["data"] and case.get("material", "readable") == "readable":
            spec = merge(plan["quote"], case.get("quote", {}))
            add_extraction(extraction, folder / "estimate-a.pdf", known_pdf_fields(spec), run["data"])
        if run["data"] and "extra" in case:
            spec = merge(plan["quote"], case["extra"])
            add_extraction(extraction, folder / "estimate-b.pdf", known_pdf_fields(spec), run["data"])
    return rows, audits, extraction


def ratio(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator}


def group_metrics(rows, documents):
    scored = len(rows)
    known_routes = [row for row in rows if "route" in row["actual"]]
    expected_fraud = {row["name"] for row in rows if row["expected"]["route"] == "fraud_review"}
    routed_fraud = {row["name"] for row in known_routes if row["actual"]["route"] == "fraud_review"}
    tp, fp, fn = len(routed_fraud & expected_fraud), len(routed_fraud - expected_fraud), len(expected_fraud - routed_fraud)
    tn = sum(row["expected"]["route"] != "fraud_review" and row["actual"]["route"] != "fraud_review"
             for row in known_routes)
    links = [link for row in rows for link in row["links"].values()]
    supports = [check for row in rows for check in row["support"]]
    extracts = [check for document in documents.values() for check in document["checks"]]
    return {
        "decision_runs": scored, "runtime_errors": scored - len(known_routes),
        "coverage_accuracy": ratio(sum(row["expected"]["coverage"] == row["actual"].get("coverage") for row in rows), scored),
        "routing_accuracy": ratio(sum(row["expected"]["route"] == row["actual"].get("route") for row in rows), scored),
        "review_rate_including_fraud": ratio(sum(row["actual"]["route"] in {"human_review", "fraud_review"}
                                                  for row in known_routes), scored),
        "human_review_only": ratio(sum(row["actual"]["route"] == "human_review" for row in known_routes), scored),
        "fraud_review_only": ratio(len(routed_fraud), scored),
        "citation_ids_exist": ratio(sum(item["evidence_exists"] for item in links), len(links)),
        "citation_locations_exist": ratio(sum(item["locator_exists"] for item in links), len(links)),
        "citation_original_passages_match": ratio(sum(item["original_passage_matches"] for item in links), len(links)),
        "conclusions_supported": ratio(sum(check["supported"] for check in supports), len(supports)),
        "extraction": {"distinct_readable_documents": len(documents), "fields": len(extracts),
                       **{kind: sum(item["outcome"] == kind for item in extracts)
                          for kind in ("correct", "missing", "wrong")}},
        "fraud_review_routing": {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": ratio(tp, tp+fp), "recall": ratio(tp, tp+fn), "f1": ratio(2*tp, 2*tp+fp+fn),
            "false_positives": sorted(routed_fraud - expected_fraud), "confirmed_fraud_labels": 0},
    }


def measure(output):
    freeze = verify_freeze(output)
    plan = read(output / "frozen-plan.json")
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="-1", VERICLAIM_OCR_LANG="eng")
    started = datetime.now(timezone.utc).isoformat()
    if (output / "metrics.json").exists():
        raise ValueError("Use a fresh prepared directory for another measurement.")
    official, official_extraction = run_official(output, plan, env)
    reserved, audits, reserved_extraction = run_reserved(output, plan, env)
    metrics = {"started_at_utc": started, "finished_at_utc": datetime.now(timezone.utc).isoformat(),
               "engine_commit": freeze["runtime"]["git_head"], "freeze_sha256": sha(output / "freeze.json"),
               "official": group_metrics(official, official_extraction),
               "reserved": group_metrics(reserved, reserved_extraction),
               "citation_rejection_controls": ratio(sum(item["passed"] for item in audits), len(audits))}
    write(output / "metrics.json", metrics)
    write(output / "case-audit.json", {"official": official, "reserved": reserved, "citation_rejections": audits,
                                       "extraction": {"official": official_extraction, "reserved": reserved_extraction}})
    print(json.dumps(metrics, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "measure", "all"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.action in {"prepare", "all"}:
            prepare(args.output.resolve())
        if args.action in {"measure", "all"}:
            measure(args.output.resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Error: {error}\n")


if __name__ == "__main__":
    main()
