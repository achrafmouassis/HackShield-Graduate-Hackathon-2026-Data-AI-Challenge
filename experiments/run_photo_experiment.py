"""Train an isolated YOLOv8n-seg pilot or score a frozen checkpoint on VehiDE."""

import argparse
from collections import Counter
from contextlib import redirect_stdout
from datetime import datetime, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

from PIL import Image, ImageDraw, ImageOps

from prepare_vehide import PALETTE, ROOT, contact_sheet, outside_repo, write_json


VEHIDE_V1_CLASSES = ("be_den", "mat_bo_phan", "mop_lom", "rach", "thung", "tray_son", "vo_kinh")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def setup_runtime(config):
    os.environ["YOLO_CONFIG_DIR"] = str(config)
    # The first import can announce creation of Ultralytics settings.
    # Keep that message out of the machine-readable inspection output.
    with redirect_stdout(sys.stderr):
        import torch
        import torchvision
        from ultralytics import YOLO, __version__, settings

        torch.set_num_threads(4)
        settings.update({"sync": False})
    return torch, YOLO, {
        "torch": torch.__version__, "torchvision": torchvision.__version__,
        "ultralytics": __version__, "cuda": torch.version.cuda,
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    }


def now():
    return datetime.now(timezone.utc).isoformat()


def training(args):
    args.output.mkdir(parents=True, exist_ok=False)
    torch, model_class, environment = setup_runtime(args.output.parent / "yolo-config")
    model = model_class(str(args.weights), task="segment")
    parameters = {
        "data": str(args.data / "dataset.yaml"), "project": str(args.output), "name": "training",
        "epochs": args.epochs, "imgsz": args.imgsz, "batch": args.batch, "device": args.device,
        "seed": args.seed, "deterministic": True, "workers": 0,
        "optimizer": "AdamW", "lr0": 0.001, "lrf": 0.01, "mosaic": 0.2, "close_mosaic": 5,
        "amp": False, "plots": False, "verbose": False, "cache": False, "patience": 0,
    }
    if args.device != "cpu" and not torch.cuda.is_available():
        raise ValueError("The requested CUDA device is unavailable.")
    summary = {
        "started_at_utc": now(), "environment": environment, "parameters": parameters,
        "initial_checkpoint": {"file": args.weights.name, "sha256": digest(args.weights),
                               "classes": list(model.names.values())},
    }
    write_json(args.output / "training.json", summary)
    start = time.perf_counter()
    model.train(**parameters)
    checkpoint = args.output / "training" / "weights" / "best.pt"
    summary.update(finished_at_utc=now(), training_seconds=time.perf_counter() - start,
                   checkpoint={"file": str(checkpoint), "sha256": digest(checkpoint)})
    write_json(args.output / "training.json", summary)
    print("Training complete:", checkpoint, summary["training_seconds"], flush=True)


def reference_mask(region, size, numpy):
    image = Image.new("1", size)
    ImageDraw.Draw(image).polygon([tuple(point) for point in region["points"]], fill=1)
    return numpy.asarray(image, dtype=bool)


def match_masks(predictions, ground_truth, threshold, numpy):
    remaining = set(range(len(ground_truth)))
    matched = []
    for item in sorted(predictions, key=lambda prediction: prediction["visual_confidence"], reverse=True):
        candidate = None
        best = 0.0
        for index in sorted(remaining):
            label, actual = ground_truth[index]
            if label != item["class"]:
                continue
            prediction = item["mask"]
            union = numpy.count_nonzero(actual | prediction)
            overlap = numpy.count_nonzero(actual & prediction) / union if union else 0.0
            if overlap > best:
                candidate, best = index, overlap
        if candidate is not None and best >= threshold:
            remaining.remove(candidate)
            matched.append((item["class"], best))
    return matched, remaining


def extract_masks(result, classes, shape):
    if result.masks is None:
        return []
    masks = result.masks.data.detach().cpu().numpy().astype(bool)
    if masks.shape[1:] != shape:
        raise ValueError("Prediction mask did not align with the original raster dimensions.")
    labels = result.boxes.cls.detach().cpu().tolist()
    confidences = result.boxes.conf.detach().cpu().tolist()
    return [{"class": classes[int(label)], "visual_confidence": float(confidence), "mask": mask}
            for label, confidence, mask in zip(labels, confidences, masks, strict=True)]


def preview_masks(image, predictions, classes):
    preview = image.convert("RGB")
    for item in predictions:
        color = PALETTE[classes.index(item["class"]) % len(PALETTE)]
        mask = Image.fromarray(item["mask"]).convert("L")
        alpha = mask.point(lambda pixel: 108 if pixel else 0)
        preview.paste(Image.new("RGB", image.size, color), (0, 0), alpha)
    return preview


def percentile(sorted_values, fraction):
    position = (len(sorted_values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    return sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * (position - lower)


def metrics(classes, truth_counts, predicted_counts, true_positives):
    rows = {}
    for label in [*classes, "micro"]:
        if label == "micro":
            truth = sum(truth_counts.values())
            predicted = sum(predicted_counts.values())
            tp = sum(true_positives.values())
        else:
            truth, predicted, tp = truth_counts[label], predicted_counts[label], true_positives[label]
        rows[label] = {"ground_truth": truth, "predictions": predicted, "tp": tp, "fp": predicted - tp,
                       "fn": truth - tp, "precision": tp / predicted if predicted else None,
                       "recall": tp / truth if truth else None}
    return rows


def evaluation(args):
    import numpy as np

    args.output.mkdir(parents=True, exist_ok=False)
    torch, model_class, environment = setup_runtime(args.output.parent / "yolo-config")
    manifest = json.loads((args.data / "manifest.json").read_text(encoding="utf-8"))
    dataset = json.loads((args.data / "dataset-summary.json").read_text(encoding="utf-8"))
    classes = dataset["classes"]
    reserved = [row for row in manifest if row["split"] == "reserved"]
    model = model_class(str(args.weights), task="segment")
    if list(model.names.values()) != classes or not reserved:
        raise ValueError("The held-out records and checkpoint damage classes must match the frozen dataset.")
    uses_cuda = args.device != "cpu"
    if uses_cuda and not torch.cuda.is_available():
        raise ValueError("The requested CUDA device is unavailable.")
    options = {"imgsz": args.imgsz, "conf": args.confidence, "iou": 0.7, "max_det": 30,
               "retina_masks": True, "device": args.device, "verbose": False}
    dev = next((row for row in manifest if row["split"] == "dev"), None)
    if not dev:
        raise ValueError("A development image is needed for warm-up.")
    with Image.open(args.data / dev["image"]) as image:
        warmup = image.convert("RGB")
    for _ in range(3):
        model.predict(warmup, **options)
    truth_counts, predicted_counts, true_positives = Counter(), Counter(), Counter()
    records, latency = [], []
    examples = {}
    started = now()
    for record in reserved:
        path = args.data / record["image"]
        with Image.open(path) as original:
            image = original.convert("RGB")
        if uses_cuda:
            torch.cuda.synchronize()
        tick = time.perf_counter()
        result = model.predict(image, **options)[0]
        if uses_cuda:
            torch.cuda.synchronize()
        latency.append((time.perf_counter() - tick) * 1000)
        predicted = extract_masks(result, classes, (image.height, image.width))
        truth = [(region["class"], reference_mask(region, image.size, np)) for region in record["regions"]]
        matches, unmatched = match_masks(predicted, truth, args.mask_iou, np)
        truth_counts.update(label for label, _ in truth)
        predicted_counts.update(item["class"] for item in predicted)
        true_positives.update(label for label, _ in matches)
        identified = {"identifier": record["identifier"], "status": "observed" if predicted else "inconclusive",
                      "reason": None if predicted else "No damage mask passed the confidence threshold.",
                      "ground_truth": [label for label, _ in truth],
                      "predictions": [{key: observation[key] for key in ("class", "visual_confidence")}
                                      for observation in predicted],
                      "matches": [{"class": label, "mask_iou": iou} for label, iou in matches],
                      "missed_classes": [truth[index][0] for index in sorted(unmatched)],
                      "latency_ms": latency[-1]}
        records.append(identified)
        if matches:
            score = max(iou for _, iou in matches)
            if "usable" not in examples or score > examples["usable"][0]:
                examples["usable"] = (score, identified, image, preview_masks(image, predicted, classes))
        if unmatched:
            missed_scratch = any(truth[index][0] == "tray_son" for index in unmatched)
            score = (not predicted, missed_scratch, len(unmatched))
            if "difficult" not in examples or score > examples["difficult"][0]:
                examples["difficult"] = (score, identified, image, preview_masks(image, predicted, classes))
    slides = [(role + " " + data["identifier"], image, overlay)
              for role, (_, data, image, overlay) in examples.items()]
    if slides:
        contact_sheet(slides, args.output / "reserved-examples.jpg", ("Original", "Predicted mask overlay"))
    summary = {
        "checkpoint": {"file": str(args.weights), "sha256": digest(args.weights)},
        "started_at_utc": started, "finished_at_utc": now(), "environment": environment,
        "held_out_images": len(reserved), "inconclusive": sum(item["status"] == "inconclusive" for item in records),
        "prediction_options": options, "matching_mask_iou": args.mask_iou,
        "latency_ms": {"average": statistics.mean(latency), "median": statistics.median(latency),
                       "p95": percentile(sorted(latency), 0.95)},
        "metrics": metrics(classes, truth_counts, predicted_counts, true_positives),
        "examples": {role: data for role, (_, data, _, _) in examples.items()},
    }
    write_json(args.output / "results.json", summary)
    write_json(args.output / "observations.json", records)
    print(json.dumps(summary, indent=2), flush=True)


def inspect_claim(args):
    command = [str(args.document_python), str(ROOT / "vericlaim.py"), "--folder", str(args.folder), "--decide"]
    if args.dataset:
        command.extend(("--dataset", str(args.dataset)))
    process = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=180)
    if process.returncode:
        raise ValueError(f"The documentary dossier could not be assessed: {process.stderr.strip()}")
    dossier = json.loads(process.stdout)
    facts = dossier["evidence_store"]["evidences"]
    inventory = next(fact["attributes"]["value"] for fact in facts
                     if fact["attributes"]["field"] == "attachment_inventory")
    attachments = {attachment["reference"]: attachment for attachment in inventory}
    photos = []
    for name in dict.fromkeys(args.photo):
        attachment = attachments.get(name)
        if not attachment or attachment["actual_format"] not in {"jpeg", "png", "webp", "tiff", "gif"}:
            raise ValueError(f"Expected an attached raster photo reference: {name}")
        photos.append(attachment)

    args.output.mkdir(parents=True, exist_ok=False)
    torch, model_class, environment = setup_runtime(args.output.parent / "yolo-config")
    model = model_class(str(args.weights), task="segment")
    classes = list(model.names.values())
    if tuple(classes) != VEHIDE_V1_CLASSES:
        raise ValueError("The checkpoint must use the seven VehiDE v1 damage classes.")
    if args.device != "cpu" and not torch.cuda.is_available():
        raise ValueError("The requested CUDA device is unavailable.")
    findings = []
    for index, attachment in enumerate(photos, 1):
        path = Path(attachment["source_ref"])
        entry = {"reference": attachment["reference"], "source_ref": str(path),
                 "status": "inconclusive", "observations": []}
        findings.append(entry)
        try:
            with Image.open(path) as raw:
                image = ImageOps.exif_transpose(raw).convert("RGB")
        except (OSError, Image.DecompressionBombError):
            entry["reason"] = "The original photo could not be decoded."
            continue
        entry["display_size"] = [image.width, image.height]
        if min(image.size) < 256:
            entry["reason"] = "The shortest image edge is below 256 pixels."
            continue
        result = model.predict(image, imgsz=args.imgsz, conf=args.confidence, iou=0.7, max_det=30,
                               retina_masks=True, device=args.device, verbose=False)[0]
        predictions = [item for item in extract_masks(result, classes, (image.height, image.width))
                       if item["mask"].any()]
        if not predictions:
            entry["reason"] = "No damage mask passed the confidence threshold."
        else:
            entry["status"] = "observed"
        overlay = f"photo-{index}-overlay.jpg"
        preview_masks(image, predictions, classes).save(args.output / overlay, quality=92)
        entry["overlay"] = overlay
        for number, prediction in enumerate(predictions, 1):
            mask = Image.fromarray(prediction["mask"])
            name = f"photo-{index}-mask-{number}.png"
            mask.save(args.output / name)
            entry["observations"].append({"class": prediction["class"],
                                          "visual_confidence": prediction["visual_confidence"],
                                          "bbox_xyxy": list(mask.getbbox()), "mask": name})
    dossier["visual_assessment"] = {
        "status": "experimental", "confidence_threshold": args.confidence,
        "checkpoint_sha256": digest(args.weights), "environment": environment, "photos": findings,
        "coordinate_space": "Original displayed raster after EXIF orientation",
        "scope": "Visible observations only. Incident date, cause and repair cost require other evidence.",
    }
    write_json(args.output / "dossier-with-visual-assessment.json", dossier)
    print(json.dumps(dossier, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    train = modes.add_parser("train")
    test = modes.add_parser("evaluate")
    inspect = modes.add_parser("inspect")
    for command in (train, test):
        command.add_argument("data", type=outside_repo)
    for command in (train, test, inspect):
        command.add_argument("weights", type=outside_repo)
        command.add_argument("output", type=outside_repo)
        command.add_argument("--imgsz", type=int, default=640)
        command.add_argument("--device", default="0")
    train.add_argument("--epochs", type=int, default=15)
    train.add_argument("--batch", type=int, default=8)
    train.add_argument("--seed", type=int, default=2026)
    test.add_argument("--confidence", type=float, default=0.25)
    test.add_argument("--mask-iou", type=float, default=0.5)
    inspect.add_argument("--folder", type=Path, required=True)
    inspect.add_argument("--dataset", type=Path)
    inspect.add_argument("--photo", required=True, action="append", help="Exact reference from attachments.")
    inspect.add_argument("--document-python", type=Path, default=Path(sys.executable))
    inspect.add_argument("--confidence", type=float, default=0.25)
    args = parser.parse_args()
    if not args.weights.is_file():
        parser.error("Use an existing local checkpoint from a trusted source.")
    if args.mode == "train":
        training(args)
    elif args.mode == "evaluate":
        if not (0 < args.confidence <= 1 and 0 < args.mask_iou <= 1):
            parser.error("Confidence and mask IoU must be in (0, 1].")
        evaluation(args)
    else:
        if not 0 < args.confidence <= 1:
            parser.error("Confidence must be in (0, 1].")
        inspect_claim(args)


if __name__ == "__main__":
    main()
