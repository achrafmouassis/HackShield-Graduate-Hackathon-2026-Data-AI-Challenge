"""Compare direct reading and OCR fallback with the same total selector."""

import argparse
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from document_reader import read_document, tesseract_path
from evidence_store import document_facts
from tests.document_fixtures import make_documents
from vericlaim import FORMAT_SAMPLE_SIZE, detect_format


ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / "data" / "sample-claim" / "repair-estimate.txt"
OUTCOMES = ("correct", "error", "abstention")


def labels(workspace, manifest):
    official = {"path": OFFICIAL, "split": "official", "amount": "1850", "currency": "EUR",
                "page": 1, "line": 5, "passage": "Montant total TTC: 1850 EUR"}
    if manifest:
        rows = json.loads(manifest.read_text(encoding="utf-8"))
        return [official] + [dict(row, path=(manifest.parent / row["path"]).resolve()) for row in rows]
    rows = make_documents(workspace)
    return [official] + [
        dict(path=path, split=split, amount=amount, currency=currency, page=page, passage=passage, bbox=bbox)
        for path, split, amount, currency, page, passage, bbox in rows
    ]


def overlap(first, second):
    def area(box):
        return (box[2] - box[0]) * (box[3] - box[1])

    width = max(0, min(first[2], second[2]) - max(first[0], second[0]))
    height = max(0, min(first[3], second[3]) - max(first[1], second[1]))
    intersection = width * height
    return intersection / (area(first) + area(second) - intersection)


def assess(label, file_format, use_ocr):
    path = label["path"]
    document = read_document(path, file_format, use_ocr=use_ocr)
    document["reference"] = path.name
    _, selection = document_facts(document)
    if selection["status"] != "selected":
        return {"outcome": "abstention", "reason": selection["reason"],
                "page_issues": [page["issue"] for page in document["pages"] if "issue" in page],
                "recognised_lines": [line for page in document["pages"] if page["method"] == "ocr"
                                     for line in page["lines"]]}
    evidence = next(candidate for candidate in selection["candidates"]
                    if candidate["evidence_id"] == selection["evidence_id"])
    attributes = evidence["attributes"]
    value, location = attributes["value"], attributes["location"]
    box_score = None
    if label.get("bbox") and location.get("bbox"):
        box_score = overlap(label["bbox"], location["bbox"])
    correct = (
        Decimal(value["amount"]) == Decimal(label["amount"])
        and value["currency"] == label["currency"]
        and location["page"] == label["page"]
        and ("line" not in label or location["line"] == label["line"])
        and " ".join(attributes["original_passage"].split()) == " ".join(label["passage"].split())
        and (not label.get("bbox") or (box_score is not None and box_score >= 0.65))
    )
    return {"outcome": "correct" if correct else "error", **attributes, "bbox_iou": box_score}


def measure(workspace, manifest):
    executable = tesseract_path()
    if not executable:
        raise ValueError("Tesseract is required for an OCR comparison.")
    engine = subprocess.run([executable, "--version"], check=True, capture_output=True, text=True, timeout=15)
    seen, records = set(), []
    for label in labels(workspace, manifest):
        path = label["path"]
        digest = sha256(path.read_bytes()).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        with path.open("rb") as stream:
            file_format = detect_format(stream.read(FORMAT_SAMPLE_SIZE + 1))
        records.append({"document": path.name, "sha256": digest, "split": label["split"],
                        "direct": assess(label, file_format, False), "ocr_fallback": assess(label, file_format, True)})

    counts = {}
    for split in ("all", *sorted({record["split"] for record in records})):
        selected = [record for record in records if split == "all" or record["split"] == split]
        counts[split] = {"documents": len(selected)}
        for method in ("direct", "ocr_fallback"):
            outcomes = Counter(record[method]["outcome"] for record in selected)
            counts[split][method] = {outcome: outcomes[outcome] for outcome in OUTCOMES}
    return {
        "annotation_source": str(manifest) if manifest else "Source-authored synthetic fixtures, no team sign-off",
        "tesseract": engine.stdout.splitlines()[0],
        "pypdfium2": version("pypdfium2"),
        "counts": counts,
        "results": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", type=Path, help="JSON labels frozen before the test.")
    args = parser.parse_args()
    try:
        with TemporaryDirectory() as folder:
            result = measure(Path(folder), args.annotations)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Error: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
