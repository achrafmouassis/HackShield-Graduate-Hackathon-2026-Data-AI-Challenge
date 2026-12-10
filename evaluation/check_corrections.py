"""Freeze and exercise new source-authored cases through the jury CLI."""

import argparse
import os
from pathlib import Path

from evaluation.prepare import ENGINE, ROOT, digests, read, runtime, write
from evaluation.run import execute


PLAN = Path(__file__).with_name("correction_cases.json")
ENVIRONMENT = dict(os.environ, CUDA_VISIBLE_DEVICES="-1", VERICLAIM_OCR_LANG="eng")


def engine_snapshot():
    return digests([*(ROOT / name for name in ENGINE), PLAN, Path(__file__)], ROOT)


def prepare(output):
    output.mkdir(parents=True)
    plan = read(PLAN)
    write(output / "labels.json", plan)
    for case in plan["cases"]:
        folder = output / "inputs" / case["name"]
        folder.mkdir(parents=True)
        write(folder / "claim.json", {
            "claim_id": f"JURY-FORMAT-{case['name'].upper()}",
            "policy_id": "POL-SYN-AUTO-001",
            "estimated_amount_eur": case["declared_amount_eur"],
            "incident": {"date": "2026-11-17", "type": "collision", "description": "Left side impact."},
            "attachments": [piece[0] for piece in case["pieces"]],
        })
        for name, *lines in case["pieces"]:
            (folder / name).write_text("REPAIR WORKSHEET\nRepair scope: left side\n" + "\n".join(lines) + "\n",
                                       encoding="utf-8")
    write(output / "freeze.json", {
        "engine": engine_snapshot(), "runtime": runtime(),
        "inputs": digests([output / "labels.json", *(output / "inputs").glob("*/*")], output),
    })


def run(output):
    freeze = read(output / "freeze.json")
    if (freeze["engine"] != engine_snapshot() or freeze["runtime"] != runtime()
            or freeze["inputs"] != digests([output / name for name in freeze["inputs"]], output)):
        raise ValueError("Frozen code, inputs or runtime changed.")
    raw = output / "cli"
    raw.mkdir()
    rows = []
    for case in read(output / "labels.json")["cases"]:
        folder = output / "inputs" / case["name"]
        result = execute(raw, case["name"], ["--folder", str(folder), "--decide"], ENVIRONMENT)
        decision = result.pop("data")
        actual, totals = [], []
        if decision is not None:
            actual = [decision[key] for key in ("coverage_decision", "route", "fraud_score")]
            for fact in decision["evidence_store"]["evidences"]:
                attributes = fact["attributes"]
                if attributes["field"] == "estimate_total_ttc":
                    totals.append([Path(fact["source_ref"]).name, attributes["value"]["amount"],
                                   attributes["value"]["currency"], attributes["location"]["page"],
                                   attributes["location"]["line"], attributes["original_passage"]])
        pieces = {name: lines for name, *lines in case["pieces"]}
        expected_totals = [[name, amount, "EUR", 1, line, pieces[name][line - 3]]
                           for name, amount, line in case["totals"]]
        rows.append({"name": case["name"], "decision": actual, "expected": case["expected"],
                     "correct_total_observations": sorted(totals) == sorted(expected_totals),
                     "total_observations": totals, "cli": result})
    write(output / "results.json", rows)
    for row in rows:
        print(row["name"], row["decision"], "totals verified:", row["correct_total_observations"])
    return int(any(row["decision"] != row["expected"] or not row["correct_total_observations"] for row in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "run"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    folder = args.output.resolve()
    if args.action == "prepare":
        prepare(folder)
        print(f"Frozen cases and annotations at {folder}.")
        return 0
    return run(folder)


if __name__ == "__main__":
    raise SystemExit(main())
