"""Prepare a reproducible VehiDE v1 split and inspect coordinate conversion."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = {"training": "0Train_via_annos.json", "validation": "0Val_via_annos.json"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
PROXY = re.compile(r"^(\d{8}_\d{6})image", re.I)
PALETTE = ("#51d9ff", "#ff884e", "#e0ff51", "#f77db5", "#b99cff", "#5af1a5", "#ee6262", "#ffce52")


def outside_repo(value):
    path = Path(value).resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("Keep the archive, images and experiment outputs outside the checkout.")
    return path


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def annotated_files(archive):
    entries = defaultdict(list)
    for info in archive.infolist():
        if not info.is_dir():
            entries[PurePosixPath(info.filename).name].append(info)
    metadata = {}
    for split, name in OFFICIAL.items():
        candidates = entries.get(name, [])
        if len(candidates) != 1:
            raise ValueError(f"Expected one {name} in the VehiDE v1 archive.")
        metadata[split] = json.loads(archive.read(candidates[0]))
    return entries, metadata


def link_images(entries, metadata):
    links = {}
    discarded = Counter()
    for official, rows in metadata.items():
        links[official] = []
        for identifier, record in rows.items():
            name = PurePosixPath(record["name"].replace("\\", "/")).name
            targets = entries.get(name, [])
            if len(targets) != 1 or Path(name).suffix.lower() not in IMAGE_SUFFIXES:
                discarded["missing_or_ambiguous_member"] += 1
                continue
            links[official].append((identifier, record, targets[0]))
    return links, discarded


def group_id(identifier, record):
    # The official release does not expose a known vehicle ID. A shared filename timestamp is a proxy.
    for key in ("vehicle_id", "inspection_id", "claim_id"):
        if record.get(key):
            return f"{key}:{record[key]}"
    timestamp = PROXY.match(record["name"])
    return f"filename_timestamp:{timestamp[1]}" if timestamp else f"record:{identifier}"


def diff_hash(image):
    tile = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    samples = list(tile.get_flattened_data())
    result = 0
    for row in range(8):
        for col in range(8):
            offset = 9 * row + col
            result = (result << 1) | bool(samples[offset] > samples[offset + 1])
    return result


def polygons(record, width, height):
    validated = []
    for region in record["regions"]:
        points = list(zip(region["all_x"], region["all_y"], strict=True))
        if len(set(points)) < 3:
            raise ValueError("Polygon has fewer than three distinct vertices.")
        if any(not (math.isfinite(x) and math.isfinite(y) and 0 <= x <= width and 0 <= y <= height) for x, y in points):
            raise ValueError("Polygon exceeds the original image dimensions.")
        edges = zip(points, points[1:] + points[:1], strict=True)
        if sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in edges) == 0:
            raise ValueError("Polygon has zero signed area.")
        validated.append({"class": region["class"], "points": points})
    return validated


def rank_order(identifier, seed, role):
    return sha256(f"{seed}/{role}/{identifier}".encode("utf-8")).digest()


def prioritized(candidates, seed, role):
    ranked = sorted(candidates, key=lambda entry: rank_order(entry[0], seed, role))
    per_class = defaultdict(list)
    for entry in ranked:
        classes = {region["class"] for region in entry[1]["regions"]}
        for label in classes:
            per_class[label].append(entry)
    seen = set()
    # Cycle through rare classes first to improve representation in a small pilot.
    class_lists = sorted(per_class.items(), key=lambda item: (len(item[1]), item[0]))
    for layer in range(max((len(bucket) for _, bucket in class_lists), default=0)):
        for _, bucket in class_lists:
            if layer < len(bucket) and bucket[layer][0] not in seen:
                seen.add(bucket[layer][0])
                yield bucket[layer]
    yield from (entry for entry in ranked if entry[0] not in seen)


def select(archive, candidates, seed, role, limit, used, rejected):
    for identifier, record, member in prioritized(candidates, seed, role):
        value = group_id(identifier, record)
        if value in used["groups"]:
            rejected["same_group_proxy"] += 1
            continue
        binary = archive.read(member)
        digest = sha256(binary).hexdigest()
        if digest in used["sha256"]:
            rejected["identical_bytes"] += 1
            continue
        try:
            with Image.open(BytesIO(binary)) as image:
                if image.getexif().get(274, 1) != 1:
                    rejected["orientation"] += 1
                    continue
                signature = diff_hash(image)
                width, height = image.size
                truth = polygons(record, width, height)
        except (OSError, ValueError, TypeError) as error:
            rejected["invalid_image_or_polygon"] += 1
            continue
        if any((signature ^ prior).bit_count() <= 4 for prior in used["similarity"]):
            rejected["near_duplicate_hash"] += 1
            continue
        used["groups"].add(value)
        used["sha256"].add(digest)
        used["similarity"].append(signature)
        yield binary, {
            "identifier": identifier, "archive_member": member.filename, "split": role, "group": value,
            "width": width, "height": height, "sha256": digest, "dhash64": f"{signature:016x}", "regions": truth,
        }
        limit -= 1
        if not limit:
            return
    raise ValueError(f"Too few distinct usable images for {role}; {limit} still needed.")


def converted_rows(record, classes):
    width, height = record["width"], record["height"]
    for polygon in record["regions"]:
        coordinates = [f"{v / size:.8f}" for x, y in polygon["points"] for v, size in ((x, width), (y, height))]
        yield f"{classes.index(polygon['class'])} " + " ".join(coordinates)


def decoded_rows(lines, width, height, classes):
    for row in lines:
        key, *coords = row.split()
        xy = [float(number) for number in coords]
        yield {"class": classes[int(key)], "points": [(x * width, y * height)
               for x, y in zip(xy[::2], xy[1::2], strict=True)]}


def outline(image, regions, classes):
    preview = image.convert("RGB")
    layer = Image.new("RGBA", preview.size)
    draw = ImageDraw.Draw(layer)
    for region in regions:
        color = PALETTE[classes.index(region["class"]) % len(PALETTE)]
        rgb = tuple(int(color[i:i+2], 16) for i in (1, 3, 5))
        points = [tuple(point) for point in region["points"]]
        if len(points) >= 3:
            draw.polygon(points, fill=(*rgb, 52), outline=(*rgb, 255), width=max(2, preview.width // 300))
    return Image.alpha_composite(preview.convert("RGBA"), layer).convert("RGB")


def contact_sheet(samples, path, note):
    tile_w, tile_h = 460, 300
    sheet = Image.new("RGB", (tile_w * 2, (tile_h + 30) * len(samples)), "#111a23")
    draw = ImageDraw.Draw(sheet)
    for index, (label, left, right) in enumerate(samples):
        y = index * (tile_h + 30)
        draw.text((10, y + 8), f"{label} | {note[0]}", fill="white")
        draw.text((tile_w + 10, y + 8), note[1], fill="white")
        for col, image in enumerate((left, right)):
            image.thumbnail((tile_w - 16, tile_h))
            sheet.paste(image, (col * tile_w + (tile_w - image.width) // 2, y + 26))
    sheet.save(path, quality=92)


def split_counts(rows):
    return {"images": len(rows), "instances": dict(sorted(
        Counter(region["class"] for record in rows for region in record["regions"]).items()
    ))}


def validate_duplicates(archive, files):
    buckets = defaultdict(list)
    for member in {item[2].filename: item[2] for candidates in files.values() for item in candidates}.values():
        buckets[(member.CRC, member.file_size)].append(member)
    repeats = []
    for members in (bucket for bucket in buckets.values() if len(bucket) > 1):
        by_content = defaultdict(list)
        for member in members:
            by_content[sha256(archive.read(member)).hexdigest()].append(member.filename)
        repeats.extend(group for group in by_content.values() if len(group) > 1)
    return repeats


def prepare(archive_path, output, seed, counts):
    output.mkdir(parents=True, exist_ok=False)
    classes, manifest, previews = [], [], []
    rejected = Counter()
    used = {"sha256": set(), "groups": set(), "similarity": []}
    with ZipFile(archive_path) as archive:
        entries, metadata = annotated_files(archive)
        links, skipped = link_images(entries, metadata)
        duplicates = validate_duplicates(archive, links)
        classes = sorted({region["class"] for records in metadata.values() for row in records.values()
                          for region in row["regions"]})
        for role, official in (("reserved", "validation"), ("train", "training"), ("dev", "training")):
            image_dir, label_dir = (output / kind / role for kind in ("images", "labels"))
            image_dir.mkdir(parents=True)
            label_dir.mkdir(parents=True)
            for binary, record in select(archive, links[official], seed, role, counts[role], used, rejected):
                identifier = record["identifier"]
                name = sha256(identifier.encode("utf-8")).hexdigest()[:24]
                image_path = image_dir / (name + PurePosixPath(record["archive_member"]).suffix.lower())
                image_path.write_bytes(binary)
                rows = list(converted_rows(record, classes))
                (label_dir / f"{name}.txt").write_text("\n".join(rows) + ("\n" if rows else ""), encoding="ascii")
                decoded = list(decoded_rows(rows, record["width"], record["height"], classes))
                errors = [abs(after - before) for old, new in zip(record["regions"], decoded, strict=True)
                          for q, r in zip(old["points"], new["points"], strict=True)
                          for before, after in zip(q, r, strict=True)]
                record["max_roundtrip_error_px"] = max(errors, default=0)
                if record["max_roundtrip_error_px"] > 0.01:
                    raise ValueError(f"Conversion drift on {identifier}.")
                record["image"] = image_path.relative_to(output).as_posix()
                manifest.append(record)
                if role == "train" and len(previews) < 4:
                    with Image.open(image_path) as original:
                        previews.append((identifier, outline(original, record["regions"], classes),
                                         outline(original, decoded, classes)))
            print(role, split_counts([row for row in manifest if row["split"] == role]), flush=True)
    contact_sheet(previews, output / "annotation-audit.jpg", ("Official polygons", "Decoded YOLO polygons"))
    summary = {
        "dataset_version": 1,
        "seed": seed,
        "classes": classes,
        "official": {name: split_counts(rows.values()) for name, rows in metadata.items()},
        "linked": {name: len(rows) for name, rows in links.items()},
        "record_fields": sorted({key for rows in metadata.values() for record in rows.values() for key in record}),
        "missing_or_ambiguous_member": skipped["missing_or_ambiguous_member"],
        "exact_duplicate_groups": duplicates,
        "rejections_during_sampling": dict(sorted(rejected.items())),
        "splits": {role: split_counts([row for row in manifest if row["split"] == role]) for role in counts},
        "maximum_roundtrip_error_px": max(row["max_roundtrip_error_px"] for row in manifest),
        "visual_check_ids": [row[0] for row in previews],
    }
    write_json(output / "dataset-summary.json", summary)
    write_json(output / "manifest.json", manifest)
    write_json(output / "split-ids.json", {role: [row["identifier"] for row in manifest if row["split"] == role]
                                          for role in counts})
    config = {"path": output.as_posix(), "train": "images/train", "val": "images/dev", "names": classes}
    write_json(output / "dataset.yaml", config)  # JSON is valid YAML.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=outside_repo)
    parser.add_argument("output", type=outside_repo)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--train", type=int, default=512)
    parser.add_argument("--dev", type=int, default=96)
    parser.add_argument("--reserved", type=int, default=128)
    args = parser.parse_args()
    counts = {role: getattr(args, role) for role in ("train", "dev", "reserved")}
    if min(counts.values()) <= 0:
        parser.error("Each sample size must be positive.")
    prepare(args.archive, args.output, args.seed, counts)


if __name__ == "__main__":
    main()
