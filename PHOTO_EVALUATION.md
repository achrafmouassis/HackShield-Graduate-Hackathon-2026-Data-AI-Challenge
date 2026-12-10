# Vehicle-damage segmentation pilot

## Scope and dataset

Work started on 10 December 2026 at 00:28 Africa/Casablanca. The one-person deadline was 04:28. Stop conditions were exhaustion of that budget, unavailable data or compute after verification, or failure to obtain aligned annotations, a reproducible reserved set and inspectable observations.

Kaggle identifies VehiDE dataset 3685629, version 1, released 31 August 2023, and labels the dataset Apache 2.0. The downloaded archive SHA-256 is `1e5fcf602cca8ccb532dee7b042c1c3c592076eb264b386918360e033d96a98a`. The study also discusses the licenses of the source images. The archive, photos, generated images, and model weights stayed outside Git. The public download used no Kaggle credentials. [Kaggle release](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection), [dataset study](https://doi.org/10.1080/24751839.2024.2367387).

The archive contains `0Train_via_annos.json` and `0Val_via_annos.json`. The JSON keys agree with their `name` fields. All 13,945 records joined to a unique image basename in the archive. Each region stores pixel coordinate lists `all_x` and `all_y`, and a raw `class`. The two files contain 30,046 and 6,035 polygons. The documented study describes eight categories. The downloaded v1 files contain seven, retained verbatim here.

| Class | Official training instances | Official validation instances | Pilot train | Development | Reserved |
| --- | ---: | ---: | ---: | ---: | ---: |
| `be_den` | 2324 | 458 | 122 | 22 | 32 |
| `mat_bo_phan` | 2370 | 448 | 118 | 21 | 34 |
| `mop_lom` | 4709 | 972 | 217 | 35 | 61 |
| `rach` | 4546 | 963 | 221 | 36 | 62 |
| `thung` | 2006 | 417 | 140 | 27 | 27 |
| `tray_son` | 12267 | 2380 | 580 | 77 | 127 |
| `vo_kinh` | 1824 | 397 | 93 | 17 | 22 |
| **Images** | **11,621** | **2,324** | **512** | **96** | **128** |

Seed 2026 fixes the SHA-256 ordering and class-balancing cycle. Training and development come from the official training file. The reserved lot comes from the official validation file and was excluded from checkpoint selection. An independent preparation pass reproduced all 736 IDs byte for byte. The [frozen split IDs](experiments/vehide-v1-split-ids.json) record all three lots.

An archive-wide CRC and byte-length candidate check followed by SHA-256 found 18 exact duplicate groups, including five that span the original splits. The selected 736 files have unique hashes and group keys, with no 64-bit dHash pair at a distance of four or less. Sampling rejected 12 files with an already selected filename-time group, two dHash near matches, one non-upright EXIF image and 85 unusable image or polygon candidates. The released records provide no vehicle or inspection ID. The filename-time prefix is a proxy. Similar vehicle views can evade it and dHash.

The converter divided original points by raster width and height. The largest measured round-trip difference was 0.00001024 px. Four real image pairs with original and decoded polygons were inspected before training, including `z2240958429344_01f0ea0080463268dd9bdce435d2a271.jpg` and `07012020_103639image837767.jpg`. The complete local comparison is in `pilot-data/annotation-audit.jpg`.

## Hardware and model

Windows exposed an NVIDIA RTX 3060, 12,288 MiB VRAM, compute capability 8.6 and driver 610.88. A separate Python 3.14.2 environment ran PyTorch 2.11.0+cu128, torchvision 0.26.0+cu128, CUDA 12.8, Ultralytics 8.4.231, OpenCV 5.1.0, Pillow 13.0.0 and NumPy 2.5.4. A CUDA tensor operation returned the expected sum of 3.0. No prior team VehiDE experiment or weight was found in the checked locations.

Initialization used official `yolov8n-seg.pt` from `v8.4.0`, SHA-256 `a7cd8f929e1903d78a12a48efecab430209f18dc46cb96c3599a5980c63c423c`. It exposed 80 COCO labels including `car`. The pilot adjusted it to the seven damage classes above. Ultralytics provides AGPL-3.0 and Enterprise terms. This was an isolated local experiment. [YOLOv8 documentation](https://docs.ultralytics.com/models/yolov8/), [official weights](https://github.com/ultralytics/assets/releases/download/v8.4.0/yolov8n-seg.pt), [Ultralytics licensing](https://www.ultralytics.com/license).

Settings were 15 epochs, 640 px, batch 8, seed 2026, deterministic mode, AdamW, learning rate 0.001, final LR factor 0.01, mosaic 0.2 with the final five epochs closed, zero data-loader workers, and AMP disabled. The 96 development images selected `best.pt`. Detailed settings and epoch logs are local in `pilot-train/training/args.yaml` and `pilot-train/training/results.csv`.

The measured training call took 311.36 seconds, from 02:41:25 to 02:46:36 Casablanca time. The evaluated checkpoint is `pilot-train/training/weights/best.pt`, SHA-256 `a4f68faf3d6135bf3d8e8f2a842405acd6ef270bf7eca9089d65e8a32da65aa9`. The exact checkpoint, trainer settings and runtime metadata remain in the local photo experiment directory.

## Reserved evaluation

The confidence threshold was 0.25, box NMS IoU 0.70 and the prediction cap 30 masks per photo. Each binary prediction was restored to original image dimensions. Matching sorted predictions by descending confidence and assigned each to the best still-unmatched same-class ground-truth polygon at mask IoU ≥ 0.50. Unmatched predictions and ground truths counted as false positives and false negatives, respectively. A class with zero predictions has undefined precision.

| Class | Reference masks | Predictions | TP | FP | FN | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `be_den` | 32 | 0 | 0 | 0 | 32 | — | 0.00% |
| `mat_bo_phan` | 34 | 17 | 9 | 8 | 25 | 52.94% | 26.47% |
| `mop_lom` | 61 | 2 | 1 | 1 | 60 | 50.00% | 1.64% |
| `rach` | 62 | 5 | 2 | 3 | 60 | 40.00% | 3.23% |
| `thung` | 27 | 10 | 3 | 7 | 24 | 30.00% | 11.11% |
| `tray_son` | 127 | 10 | 2 | 8 | 125 | 20.00% | 1.57% |
| `vo_kinh` | 22 | 11 | 4 | 7 | 18 | 36.36% | 18.18% |
| **Micro** | **365** | **55** | **21** | **34** | **344** | **38.18%** | **5.75%** |

On 128 reserved photos, 85 were inconclusive at the fixed threshold. Synchronized single-image GPU wall time after three warm-ups was 11.63 ms mean, 10.55 ms median and 14.26 ms p95. It includes preprocessing, network inference, suppression and output mask restoration. File decoding, reference matching and rendering examples are outside this measurement.

- Usable example `09012020_163057image852291.jpg` contained a missing component detected as `mat_bo_phan`, with visual confidence 0.32986 and mask IoU 0.95391. The same photo had three annotated scratches that the model missed.
- Difficult example `17012020_140434image487775.jpg` shows a dark panel with glare and multiple annotated defects. No mask met the confidence threshold. All twelve labelled regions counted as false negatives. The visualization shows the empty prediction on the original.

The original and prediction side-by-side are in local `pilot-eval/reserved-examples.jpg`. Per-photo results are in `pilot-eval/observations.json` and raw counts in `pilot-eval/results.json`. Results describe this sampled split and checkpoint. The class sampling, remaining vehicle leakage possibilities, and one short fine-tune limit generalization.

## Integration decision

Retain the measured photo path as a separate, explicit experiment. The standard dossier command leaves it off. The low recall and 85 inconclusive images justify manual use of any visual findings. Visual confidence describes the model's mask observation. The optional wrapper adds a `visual_assessment` section, with no weight in documentary arbitration or fraud risk.

## Reproduce from the repository root

Use the core requirements and Tesseract listed in the [README](README.md). Keep photo artifacts outside the checkout. Use an unused directory for each new output.

```powershell
$photo = Join-Path $env:LOCALAPPDATA 'VeriClaimPhoto'
New-Item -ItemType Directory -Force -Path $photo | Out-Null
$archive = Join-Path $photo 'vehide-v1.zip'
$weights = Join-Path $photo 'yolov8n-seg.pt'
curl.exe --fail --location --output $archive 'https://www.kaggle.com/api/v1/datasets/download/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection?datasetVersionNumber=1'
curl.exe --fail --location --output $weights 'https://github.com/ultralytics/assets/releases/download/v8.4.0/yolov8n-seg.pt'
py -3.14 -m venv (Join-Path $photo 'venv')
$vision = Join-Path $photo 'venv/Scripts/python.exe'
& $vision -m pip install --index-url https://download.pytorch.org/whl/cu128 'torch==2.11.0+cu128' 'torchvision==0.26.0+cu128'
& $vision -m pip install 'ultralytics==8.4.231' 'opencv-python==5.1.0.95' 'Pillow==13.0.0' 'numpy==2.5.4'
$data = Join-Path $photo 'pilot-data'
$train = Join-Path $photo 'pilot-train'
$eval = Join-Path $photo 'pilot-eval'
py -3.14 .\experiments\prepare_vehide.py $archive $data --seed 2026 --train 512 --dev 96 --reserved 128
Invoke-Item (Join-Path $data 'annotation-audit.jpg')
```

Inspect the original and converted polygons before running the training command.

```powershell
& $vision .\experiments\run_photo_experiment.py train $data $weights $train --imgsz 640 --device 0 --epochs 15 --batch 8 --seed 2026
$best = Join-Path $train 'training/weights/best.pt'
& $vision .\experiments\run_photo_experiment.py evaluate $data $best $eval --imgsz 640 --device 0 --confidence 0.25 --mask-iou 0.50
```

The optional dossier command accepts the exact attachment reference from an external dossier. It writes original-resolution masks, overlays and visual confidence beside the documentary result. A mask supports a visible observation. Incident date, cause and repair cost require other evidence.

```powershell
$documentPython = py -3.14 -c "import sys; print(sys.executable)"
& $vision .\experiments\run_photo_experiment.py inspect $best (Join-Path $photo 'case-photo-result') --folder $claimFolder --photo 'damage.jpg' --document-python $documentPython --imgsz 640 --device 0 --confidence 0.25
```

Optional inspection returns `inconclusive` if decoding fails, the shortest edge is below 256 px, or no mask passes the threshold. Evaluation retained every selected photo and counted unmatched reference masks even on inconclusive images.

## Final documentary validation

In a local technical fixture with two independent benchmark photos, the optional command reported the `mat_bo_phan` mask and one `inconclusive` photo. Removing `visual_assessment` from the output yielded identical documentary JSON to the standard CLI, including the fraud score. The photos are benchmark examples and the documentary portion is synthetic.

For the final core check, CUDA visibility was disabled and the starting and trained checkpoint files were temporarily withheld. The ordinary interpreter had no PyTorch. The suite passed 35 tests, with zero failures or skips, and the five-document OCR comparison reproduced the prior numbers. All four official cases ran directly with their prior decisions. The local checkpoints were restored afterward.

| Case | Coverage | Route | Risk |
| --- | --- | --- | --- |
| CLM-SYN-001 | covered | automatic | low |
| CLM-SYN-002 | undetermined | human_review | unknown |
| CLM-SYN-003 | undetermined | fraud_review | high |
| CLM-SYN-004 | not_covered | automatic | low |

```powershell
$env:CUDA_VISIBLE_DEVICES = '-1'
py -3.14 -m unittest discover -s tests -v
if ($LASTEXITCODE -eq 0) { py -3.14 -m tests.measure_documents }
```
