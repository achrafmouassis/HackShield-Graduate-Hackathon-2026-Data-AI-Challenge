# Coverage and routing evaluation

## Official pack

Run from the repository root after installing the dependencies and local OCR engine documented in the README.

```powershell
foreach ($case in 'CLM-SYN-001','CLM-SYN-002','CLM-SYN-003','CLM-SYN-004') {
    py -3.14 .\vericlaim.py --claim-id $case --decide
}
```

| Case | Coverage decision | Route | Fraud risk | Score | Clauses | Final payment |
| --- | --- | --- | --- | ---: | --- | --- |
| CLM-SYN-001 | `covered` | `automatic` | `low` | 0 | C-01, C-05 | EUR 1550 |
| CLM-SYN-002 | `undetermined` | `human_review` | `unknown` | 0 | C-03 | — |
| CLM-SYN-003 | `undetermined` | `fraud_review` | `high` | 0.75 | C-01, C-04 | — |
| CLM-SYN-004 | `not_covered` | `automatic` | `low` | 0 | C-02 | — |

- CLM-SYN-001 used the EUR 1850 estimate and the EUR 300 deductible on `POL-SYN-AUTO-001`.
- CLM-SYN-002 requested a dated, itemized repair estimate with the damaged parts, tax-inclusive total, and currency.
- CLM-SYN-003 presented the EUR 9800 declaration and the EUR 1850 estimate side by side. The estimate was dated 2026-11-18 and the incident 2026-11-25. The earlier issue date scored 0.75 and triggered a request to verify whether the estimate was for this incident or prior repairs. The supplied facts did not establish that the amounts referred to the same vehicle and scope. The amount figures contributed no points.
- CLM-SYN-004 cited the declaration passage `Engine failure without a collision.` for C-02.

## Independence and error checks

| Control | Observed result |
| --- | --- |
| Only the claim ID changed in a copy | Business output stayed identical. |
| Same ID, declared impact moved from the side to the rear | Decision changed from automatic coverage to human review because the estimate’s scope no longer matched. |
| Policy period ended before the incident | The date condition in C-01 failed and the collision decision was `not_covered`. |
| Concurrent effective policy records with the same ID | Human review until the version was specified. Selecting version 2026.2 used its EUR 450 deductible. Matching vehicle identifiers also disambiguated a separate pair. |
| Declaration, estimate, catalog and contract moved out of reach | The same decision was reproduced from the verified EvidenceStore. File operations were blocked during the arbiter call. |
| Unknown evidence ID, changed verified passage, or score below 0 or above 1 | Arbitration rejected the input before returning any decision. A changed contract clause also exited with code 2. |
| Missing estimate versus unreadable estimate | Both went to human review with distinct requests and risk `unknown`. |
| Alternative estimates, extra fee, and different currency | Alternative totals remained separate, fee values were cited, and amounts in different currencies were left incomparable. |
| Multiple comparable estimates carried the same type of discrepancy | The monetary rule contributed 0.65 once. |

The cumulative suite passed 35 checks on Windows with Python 3.14.2. There were zero failures and zero skips. The documentary comparison repeated the provisional results in [DOCUMENT_EVALUATION.md](DOCUMENT_EVALUATION.md). The comparison still awaits the independently annotated team lot. The four official decisions and the perturbations above exercise rule behavior on synthetic inputs. The risk levels have no measured precision, recall or probability calibration.

## Cumulative validation

```powershell
py -3.14 -m unittest discover -s tests -v
if ($LASTEXITCODE -eq 0) { py -3.14 -m tests.measure_documents }
```
