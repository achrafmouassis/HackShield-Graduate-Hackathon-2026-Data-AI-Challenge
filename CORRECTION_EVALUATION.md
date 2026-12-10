# Correction evaluation

## Reproduced defects and corrected CLI output

| Original reserved case | Before | Candidate | Source proof |
| --- | --- | --- | --- |
| `unseen-total-label` | `undetermined / human_review`, score 0, no recognized gross amount | `covered / automatic`, score 0, EUR 2,384.47 after the EUR 250.25 deductible | `estimate-a.pdf`, p. 2, line 3, `Total tax included: 2,634.72 EUR`. The native reader already exposed the words. The labelled-money parser did not recognize their order. |
| `archive-explains-date` | `undetermined / fraud_review`, score 0.75 from `estimate_predates_incident` | `undetermined / human_review`, score 0 and C-03. Confirm the applicable estimate. | `estimate-b.pdf`, p. 1, line 7 begins `Historical repair quote attached for history only.`. Line 2 records 2026-09-09. The current quote, `estimate-a.pdf`, p. 1, line 2, records 2026-10-15. The incident was 2026-10-12. |

An explicit role is recorded as a verified observation on its own estimate. The arbiter uses the sealed EvidenceStore with the same source grouping for date, scope and total. Unclear or conflicting role statements require confirmation. A generic archive mention or role statement on another attachment cannot explain an earlier estimate. CLM-SYN-003 still cites C-01 and C-04, scores 0.75 for the date check and presents EUR 9,800 and EUR 1,850 as distinct observations with unverified comparability.

## Counts and scope

| Metric | Official pack, candidate | Original reserved, recorded | Reserved replay, candidate | New synthetic cases |
| --- | ---: | ---: | ---: | ---: |
| Correct coverage | 4/4 | 10/11 | 11/11 | 6/6 |
| Correct routing | 4/4 | 9/11 | 11/11 | 6/6 |
| Any review including fraud review | 2/4 | 8/11 | 7/11 | 5/6 |
| Existing IDs with verified source locations and passages | 42/42 | 144/144 | 143/143 | — |
| Fully supported audited conclusions | 7/7 | 11/14 | 14/14 | — |
| Documentary extraction fields | 4/4 | 24/25 | 25/25 | — |
| Cases with expected total observations and citations | — | — | — | 6/6 |
| Fraud-review routing TP / FP / FN / TN | 1 / 0 / 0 / 3 | 2 / 1 / 0 / 8 | 2 / 0 / 0 / 9 | 1 / 0 / 0 / 5 |

The existing reserved lot informed the fixes. The replay evaluates regression against its original labels. Across the four official and eleven reserved decisions, coverage, routing, scores, signals, cited IDs, review requests and payments were compared. The two reproduced defects account for every difference. CLM-SYN-001 still pays EUR 1,550. The nonexistent page and genuine subtotal mutations both exited with code 2.

The six new examples use text estimates, fresh amounts, varied wording and attachment order, ambiguous totals and counterexamples. Codex authored the inputs and labels with the rationales in [the case plan](evaluation/correction_cases.json). The first attempt returned six intake errors because the fixture generator omitted a required declaration amount. The generator was corrected and the inputs and labels frozen again before successful inference. No decision or extraction code was changed after the first attempt. The successful run had zero CLI errors and zero total, coverage, routing or score mismatches. These are targeted synthetic checks. There are zero labels for confirmed fraud in any split.

## Supporting checks

- Python 3.14.2 ran 37 tests before the fixes, 39 after the total fix and 42 after both fixes, with zero failures and skips in each completed cumulative run. The documentary benchmark returned 2/5 direct and 4/5 with OCR, no wrong triplets, and one OCR abstention. The readable scan's amount was EUR 2,510.45 at page 1, line 6, with region `[82, 517, 598, 551]` at 200 DPI.
- Fresh system installation of Tesseract is **UNVERIFIED**. A disposable Windows image without Tesseract was unavailable. On such an image, use the README's `winget install` command, verify `eng` with `--list-langs` and run `py -3.14 -m tests.measure_documents` plus the scanned-PDF crop test.
- Two local vision inferences used the exact fitted checkpoint and the authorized VehiDE pilot inputs. The usable photo reproduced one `mat_bo_phan` observation with confidence 0.32986, and the difficult photo returned `inconclusive`. The original, mask and overlays were opened for inspection. Both cases retained the same documentary result. Vision stays optional. See the [original photo experiment](PHOTO_EVALUATION.md) for precision and recall.
- Independent human OCR annotations are **UNVERIFIED**. No team-authored OCR labels were available. Achraf and Omar need to annotate the TTC amount, currency, exact passage, page and bounding box independently on separately selected scans, including unreadable cases, before running the recorded comparison protocol. See the [annotation format](DOCUMENT_EVALUATION.md).

## Reproduce

Run from the repository root after README setup. Use new output directories.

```powershell
py -3.14 -m unittest discover -s tests -v
py -3.14 -m tests.measure_documents
py -3.14 -m evaluation.run all .\results\correction-replay
py -3.14 -m evaluation.check_corrections prepare .\results\correction-new
py -3.14 -m evaluation.check_corrections run .\results\correction-new
$run = '.\results\correction-replay\inputs'
py -3.14 .\vericlaim.py --folder "$run\unseen-total-label" --dataset "$run\dataset" --decide
py -3.14 .\vericlaim.py --folder "$run\archive-explains-date" --dataset "$run\dataset" --decide
```

The original frozen results remain in [the recorded summary](reports/Recorded-Evaluation.json). Each replay writes raw CLI output and citation audit files. Each new-lot run records exact file, page, line, passage, currency and Decimal-normalized amount observations. Both evaluation paths record source hashes before inference.
