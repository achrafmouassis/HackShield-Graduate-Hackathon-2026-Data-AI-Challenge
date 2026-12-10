# Live demonstration and independent synthetic evaluation

The tables below record the original frozen evaluation before the two corrections. Re-running the same plan on the current engine is a regression replay. The corrected results and the separately frozen new cases are reported in [Correction evaluation](CORRECTION_EVALUATION.md).

## Live evidence walkthrough

Start from the repository root with `py -3.14 .\demo.py`. The demo invokes the same `vericlaim.py --decide` entry point as the tests and measurements whenever a case is selected or refreshed.

| Demo step | What to inspect |
| --- | --- |
| `1`, then `payment` | EUR 1,550 payment, EUR 1,850 eligible repair base, and EUR 300 deductible. Follow the original estimate at TXT line 5 and the policy record at `policies.json#/0`. C-01 and C-05 show their original passages and evidence IDs. |
| `2`, then `why` | The review request asks for a dated, itemized repair estimate with a tax-inclusive total and currency. |
| `3`, then `why` | The EUR 9,800 declaration and EUR 1,850 estimate are shown beside the incident date of 2026-11-25 and estimate date of 2026-11-18. The handler must verify both dates and whether the estimate belongs to prior repairs. Only the date discrepancy contributes to the score. |
| `evidence N` or `open N` | Inspect the English evidence description, original passage and PDF page, TXT line or JSON Pointer. `open N` opens the original piece with the system viewer. |
| `folder PATH`, then `refresh` | Open an external dossier or re-read its current files. The live perturbation demonstration replaces only the estimate date while the same session is open. |

The optional local photo workflow opens an original and a generated mask overlay through `images N` after `photo REFERENCE`. Pass the isolated vision interpreter and fitted checkpoint to the demo. The documentary command and the fraud score are independent of visual confidence. The main benchmark left vision disabled. [Photo experiment and setup](PHOTO_EVALUATION.md).

## Protocol and frozen version

The [label plan](evaluation/holdout_plan.json) was materialized and frozen at 03:06:33 Casablanca time on 10 December 2026, before the first inference at 03:08:46. The freeze SHA-256 is `1340a4abd756179cc6a4bef9613670b0ffc988062066448ad4f48145d62ded63`. It includes the engine file and kit hashes, input PDF hashes, pre-labelled outcomes, English rationales and factual evidence checks. The underlying product commit is `238ebff55aa6181d80c70be5bc0d9f0fb3fd90ee`. No rule was updated using this lot.

The four official cases use the kit labels and are reported separately. The reserved suite includes 11 decisions and two separate citation validation controls. The latter mutate an evidence file produced from a real two-page estimate. Neither is counted as a coverage decision. Reserved cases reuse a synthetic baseline for targeted counterfactuals, which supports controlled comparisons and limits sample diversity.

## Observed counts

| Metric | Official | Reserved |
| --- | ---: | ---: |
| Correct coverage decisions | 4 / 4 | 10 / 11 |
| Correct routing decisions | 4 / 4 | 9 / 11 |
| Any review, including fraud review | 2 / 4 | 8 / 11 |
| Human review route only | 1 / 4 | 5 / 11 |
| Fraud review route only | 1 / 4 | 3 / 11 |
| Cited IDs that exist | 42 / 42 | 144 / 144 |
| Cited source locations and original passages verified | 42 / 42 | 144 / 144 |
| Pre-labelled proof links with an authentic supporting fact | 13 / 13 | 21 / 26 |
| Conclusions with all audited requirements satisfied | 7 / 7 | 11 / 14 |
| Correct documentary extraction fields | 4 / 4 | 24 / 25 |
| Missing / incorrect documentary fields | 0 / 0 | 1 / 0 |
| Decision execution errors | 0 / 4 | 0 / 11 |

The existence denominator counts distinct emitted evidence IDs per case. Source verification independently checks the locator and quoted passage in the piece. Semantic support uses the pre-labelled fact requirements for a specific clause or risk signal. It requires the correct authentic value and the link in that conclusion's own cited evidence. The conclusion-level row also checks the required review wording or payment when specified. These counts use different denominators.

Extraction counts four fields on the one shared official estimate and 25 fields on six distinct readable reserved PDFs, deduplicated by content within each split. Absent and unreadable estimates are separate availability cases. A genuine pre-tax subtotal was rejected as proof of a TTC amount. A nonexistent page was also rejected. Both validation controls returned exit code 2.

### Observed errors and fraud-routing labels

- `unseen-total-label` had `Total tax included: 2,634.72 EUR` on page 2. The engine missed that amount and returned `undetermined / human_review`. The frozen label is `covered / automatic`.
- `archive-explains-date` contains a timely current estimate and an earlier quote explicitly marked as historical. The engine referred the case to fraud review. The frozen label calls for ordinary human review. This is one false positive for **fraud-review routing**.
- Official routing yielded **TP 1, FP 0, FN 0, TN 3**, precision 1/1, recall 1/1 and F1 2/2. Reserved routing yielded **TP 2, FP 1, FN 0, TN 8**, precision 2/3, recall 2/2 and F1 4/5. There are zero independently confirmed fraud labels. Fraud detection accuracy and calibration cannot be measured from these routing labels.

### Times per decision

Windows 11 ran Python 3.14.2, PDFium 5.15.2 and Tesseract 5.4.0.20240606 in the documentary environment, on an AMD Ryzen 5 7600X with 12 logical processors and approximately 31.1 GiB RAM. GPU visibility was disabled. Time is cold process wall time from CLI launch through captured JSON and excludes the benchmark's separate offline citation audit. The recorded measurement includes one execution per decision, plus two authentic evidence extractions and two tampered-evidence validations, for **19 CLI executions**.

| Split | Case | Wall time (ms) |
| --- | --- | ---: |
| Official | CLM-SYN-001 | 240.79 |
| Official | CLM-SYN-002 | 238.92 |
| Official | CLM-SYN-003 | 244.11 |
| Official | CLM-SYN-004 | 246.53 |
| Reserved | baseline | 243.32 |
| Reserved | identifier-only | 237.05 |
| Reserved | changed-amount | 232.75 |
| Reserved | missing-estimate | 233.30 |
| Reserved | unreadable-estimate | 235.12 |
| Reserved | outside-period | 238.83 |
| Reserved | two-alternatives | 237.35 |
| Reserved | declared-towing | 235.96 |
| Reserved | earlier-quote | 239.20 |
| Reserved | archive-explains-date | 242.81 |
| Reserved | unseen-total-label | 244.71 |

The two validation calls took 242.04 ms and 240.12 ms, after their authentic extraction calls took 231.29 ms and 237.32 ms. The commands made no billable external API calls. To estimate local electricity cost, meter repeated active runs, divide incremental watt-hours by 1,000, and multiply by the local electricity rate per kWh. This run measured time and had no power or tariff measurement. It does not support a total operating-cost estimate.

## Regenerate and inspect saved output

Install the application and test requirements from the [README](README.md). Use a new output directory per evaluation.

```powershell
py -3.14 -m evaluation.run all .\results\task5-replay
py -3.14 -m evaluation.live_demo .\results\task5-replay
```

The recorded run lives in `results/task5/`. `metrics.json` contains denominators and numerators. `case-audit.json` contains per-case details, wall times and the proof checks. The `official/` and `reserved/` directories preserve the actual CLI output and errors. The `inputs/` and `freeze.json` preserve the materialized and hashed synthetic fixtures. An independent replay reproduced the counts without pooling its timings. The cumulative regression suite passed 37 tests with zero failures or skips, and the documentary comparison repeated its previous counts.

The recorded live perturbation is in `demo-verified/modified-piece.txt`. At the same claim identifier, the estimate changed from 2026-10-15 to 2026-10-03 after its initial display. The refreshed output changed from `covered / automatic` to `undetermined / fraud_review` and asked the handler to check prior repairs. This replay used a working copy outside the frozen inputs. `demo-verified/photo-optional.txt` records the original-image path and the generated overlay for the optional fitted model.

These results can describe the frozen synthetic suite and the listed failures. Four official cases and eleven counterfactual decisions cannot establish real-world insurance or fraud performance, and one timed run per dossier does not establish a latency distribution.
