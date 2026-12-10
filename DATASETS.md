# Datasets and privacy

## Getting started

Use the synthetic dossier in `data/sample-claim`. It contains a vector illustration of vehicle damage, a JSON form, and a text repair estimate. It lets teams test the workflow without downloading additional data or exposing personal data. The `.txt` file acts as a readable document and can be replaced with a PDF in a working copy.

The [synthetic claims dataset](data/synthetic-dataset/README.md) covers four insurance scenarios, with policies and synthetic clauses.

## Public data sources

| Modality | Examples |
| --- | --- |
| Vehicle damage | VehiDE, CarDD, Stanford Cars |
| Document understanding | DocVQA, FUNSD |
| Tabular fraud | Public first notice of loss (FNOL) datasets |
| Audio | Common Voice |
| Contracts | Public regulations and synthetic corpora |

## Vehicle-damage images

VehiDE is the dataset recommended in the organizer email. CarDD is an additional source. The CarDD authors provide a [license form](https://cardd-ustc.github.io/docs/CarDD_license.pdf) and a [download link](https://drive.google.com/file/d/1bbyqVCKZX5Ur5Zg-uKj0jD0maWAVeOLx/view?usp=sharing).

| Source | Contents | Size or format | Listed license or note |
| --- | --- | --- | --- |
| [VehiDE on Kaggle](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) | Vehicle-damage detection and segmentation | 13,945 photos, over 32,000 instances, JSON annotations | Apache 2.0 on the listing |
| [Official CarDD](https://cardd-ustc.github.io/) | Annotated vehicle damage | About 4,000 high-resolution images, over 9,000 instances, 6 categories | License form required |
| [COCO Car Damage Detection](https://www.kaggle.com/datasets/lplenka/coco-car-damage-detection-dataset) | Damage and affected parts in COCO format | 80 images, train/validation/test splits, boxes and segments | CC0 on the listing |
| [CarDD with YOLO labels](https://www.kaggle.com/datasets/gabrielfcarvalho/cardd-with-yolo-annotations-images-labels) | CarDD files formatted for YOLO | 8,001 files, 6 YOLO classes | CC BY-NC 4.0 on the listing. Check the CarDD license as well |
| [Car damage parts detection](https://www.kaggle.com/datasets/shubhammkumaar/car-damage-parts-detection) | Parts, damage types, and polygons | 63 LABELME annotations with embedded images | MIT on the listing |
| [Kaggle vehicle-damage search](https://www.kaggle.com/datasets?search=car%20damage) | Additional datasets | Quality varies | Check each dataset's license |

Use the original authors' download and license instructions for CarDD and keep the downloaded files local. Teams can use only the supplied synthetic files.

## Fraud and insurance claim data

These datasets mainly contain tabular data for fraud analysis.

| Source | Use | Listed license or note |
| --- | --- | --- |
| [Vehicle Insurance Claim Fraud Detection](https://www.kaggle.com/datasets/shivamb/vehicle-claim-fraud-detection) | Vehicle, accident, and policy attributes with the `FraudFound_P` label | CC0 on the listing |
| [Fraudulent Claim on Cars Physical Damage](https://www.kaggle.com/datasets/surekharamireddy/fraudulent-claim-on-cars-physical-damage) | First-party physical damage fraud | CSV. The listing gives the license as Other. Verify before use |
| [Kaggle insurance claim search](https://www.kaggle.com/datasets?search=insurance%20claim) | Other insurance claim and fraud datasets | Quality, labels, and licenses vary |

## Accidents and road context

| Source | Use |
| --- | --- |
| [Kaggle accident search](https://www.kaggle.com/datasets?search=car%20accident) | Images or accident data, depending on the dataset |
| [US Accidents 2016-2023](https://www.kaggle.com/datasets/sobhanmoosavi/us-accidents) | Tabular accident context |
| [Car Accident Dataset](https://www.kaggle.com/datasets/nextmillionaire/car-accident-dataset) | Accident data to assess before use |

## Documents and audio

- [DocVQA](https://huggingface.co/datasets/nielsr/docvqa_ger) provides document question-answering data.
- [FUNSD](https://guillaumejaume.github.io/FUNSD/) provides scanned forms and structured fields.
- [Common Voice](https://commonvoice.mozilla.org/datasets) provides speech to test transcription.

## Restrictions

- Keep real customer data, license plates, addresses, and signatures out of the repository.
- Keep API keys and tokens out of Git.
- Verify the license, source attribution, and redistribution terms before adding any dataset.
- Do not present the prototype output as a real insurance decision.
- Do not train or evaluate on undocumented personal data.

## Evaluation set

The final evaluation set may be kept outside the public repository. Publish its description, labels, and protocol while protecting sensitive data.
