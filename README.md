# VeriClaim Hackathon

VeriClaim is an automobile insurance claim triage prototype for the HackShield 2026 Data & AI Challenge. The challenge calls for a traceable decision, a fraud risk score, and a draft letter. This branch implements local claim intake, cited documentary evidence extraction, and coverage and risk routing.

## Run claim intake

Install Python 3.14 and open a terminal at the repository root. The intake mode uses only the Python standard library and runs offline. It was tested on Windows with Python 3.14.2 via the Python launcher.

```powershell
py -3.14 --version
py -3.14 .\vericlaim.py --claim-id CLM-SYN-001
py -3.14 .\vericlaim.py --folder .\data\sample-claim
```

To try a standalone dossier outside the repository, run the following PowerShell commands. The example copies the supplied demonstration files and changes only the claim identifier in the copied declaration. For a jury dossier, set `$claimFolder` to the directory containing its `claim.json` and run the last command.

```powershell
$claimFolder = Join-Path ([System.IO.Path]::GetTempPath()) ("vericlaim-" + [guid]::NewGuid())
Copy-Item -LiteralPath .\data\sample-claim -Destination $claimFolder -Recurse
$declaration = Join-Path $claimFolder "claim.json"
(Get-Content -LiteralPath $declaration -Raw).Replace('"CLM-DEMO-001"', '"JURY-EXAMPLE-001"') |
    Set-Content -LiteralPath $declaration -Encoding utf8 -NoNewline
py -3.14 .\vericlaim.py --folder $claimFolder
```

On a system with Python 3.14 available as `python3`, the official case can be run with `python3 vericlaim.py --claim-id CLM-SYN-001`.

### Inputs and output

- `--claim-id` selects an entry in the bundled `data/synthetic-dataset/claims.json`. Piece references are relative to that declaration file. The policy is selected by `policy_id` in `policies.json`.
- `--folder` reads the directory's `claim.json`. It accepts the demonstration format with an embedded `policy` and the synthetic format with a top-level `policy_id`. Piece references are relative to `claim.json`; preserve the relative layout when copying a dossier. Use `--dataset PATH` to select a different catalog directory for a declaration with a top-level `policy_id`.
- Pass an absolute path to the script to invoke it from anywhere. The bundled catalog is located relative to the script. Relative CLI arguments are resolved from the current working directory.
- Exit code `0` returns a JSON inventory on standard output with declaration and policy source paths and JSON Pointers. Each attachment has an absolute path, original reference, declared type, detected format, and status. The demo estimate has `declared_type: "pdf"` and `actual_format: "txt"`. For string-only attachment references, the declared type is `null`. A missing file has status `missing` and format `null`; the remaining pieces are still listed.
- Exit code `2` reports invalid JSON, missing required fields, unknown IDs, or invalid references in English on standard error. Successful intake inventories what was supplied.
- Format detection uses signatures and UTF-8 text checks on the first 8 KiB. An unrecognized signature or text encoding can yield `unknown`. A detected format does not guarantee that the entire file is valid.

## Run documentary evidence extraction

Install the pinned Python packages from the repository root. PDFium reads embedded PDF text and renders image-only PDF pages. Tesseract runs locally for those pages and for raster attachments. TXT and embedded PDF text remain available if Tesseract is missing.

```powershell
py -3.14 -m pip install -r .\requirements.txt
winget install --id UB-Mannheim.TesseractOCR --exact --version 5.4.0.20240606 --source winget
& "$env:ProgramFiles\Tesseract-OCR\tesseract.exe" --version
& "$env:ProgramFiles\Tesseract-OCR\tesseract.exe" --list-langs
```

Windows verification used the UB Mannheim build `5.4.0.20240606` and its bundled `eng` model. The CLI checks the default Windows installation directory and `PATH`. Set `VERICLAIM_TESSERACT` to the full executable path for a custom location. For multiple recognition languages, install the matching traineddata files and set `VERICLAIM_OCR_LANG`, for example `eng+fra`. The measured run used `eng`. See the [Windows installer releases](https://github.com/UB-Mannheim/tesseract/releases/tag/v5.4.0.20240606) and [Tesseract CLI documentation](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html).

```powershell
$store = py -3.14 .\vericlaim.py --claim-id CLM-SYN-001 --evidence-store
$store | Set-Content -LiteralPath .\claim-evidence.json -Encoding utf8
py -3.14 .\vericlaim.py --claim-id CLM-SYN-001 --validate-evidence .\claim-evidence.json
```

Use the same mode with `--folder $claimFolder` for a jury dossier. The validator re-reads the source dossier with the current engine and settings. It checks the JSON Schema, source membership, JSON Pointer or page and line, passage, field, normalized value, and OCR location. Exit code `2` signals invalid content. Use the same source paths and OCR configuration when revalidating an exported file.

For an external dossier with an OCR total, export the verified crop from the source PDF or image. The coordinates are `[left, top, right, bottom]` in pixels from the top-left of the original raster or the PDF page rendered at the cited DPI. Choose a new file name if the PNG already exists.

```powershell
$store = py -3.14 .\vericlaim.py --folder $claimFolder --evidence-store
$store | Set-Content -LiteralPath .\scan-evidence.json -Encoding utf8
$total = ($store | ConvertFrom-Json).evidences | Where-Object {
    $_.attributes.field -eq 'estimate_total_ttc' -and $_.attributes.location.method -eq 'ocr'
} | Select-Object -First 1
py -3.14 .\vericlaim.py --folder $claimFolder --validate-evidence .\scan-evidence.json --crop-evidence $total.evidence_id .\total-region.png
```

- Each observation has a stable ID, exact source path, location, original passage and normalized value. Native document lines are preserved in `documents.pages`. OCR passage text is the engine's words joined with spaces. OCR line confidence is the lowest reported word confidence on that line.
- Monetary values use decimal strings plus a separate currency code. Form and estimate amounts remain separately cited. The tax-inclusive total, subtotal, tax, deposit and balance are distinct fields. The schema's `pdf` source type also serves as the document category for TXT, whose method is recorded as `txt`.
- `documents.total_selection` records a selected, ambiguous or abstained total. Only a selected total enters the observations as `estimate_total_ttc`. The required `fraud.score` field carries a schema placeholder of `0` with `fraud.status: "not_assessed"`. Intake and extraction do not assess coverage or fraud.
- The selector uses explicit French and English labels on the same line as the value. A separate currency header or an unspecified `$` cannot establish currency. PDF pages with embedded text use that layer, so a mixed page with native text and a raster-only total can be missed.

### Run cumulative regression and the comparison

```powershell
py -3.14 -m pip install -r .\requirements-test.txt
py -3.14 -m unittest discover -s tests -v
py -3.14 -m tests.measure_documents
```

The OCR checks require Tesseract and do not skip when it is unavailable. See the [documentary evaluation](DOCUMENT_EVALUATION.md) for the observed counts and how to supply independent annotations.

## Assess coverage and route a claim

```powershell
py -3.14 .\vericlaim.py --claim-id CLM-SYN-001 --decide
py -3.14 .\vericlaim.py --folder $claimFolder --decide
```

The output includes the coverage decision, route, risk level, score, checks, citations, and the decision-ready EvidenceStore. Each clause reports its exact contract passage and line range, the condition assessed, and the IDs of the supporting observations. A covered estimate shows the eligible repair base, deductible, and final payment in decimal EUR strings.

The intake catalog retains all rows with the declared `policy_id`. Selection uses the incident date and checks optional `policy_version` and vehicle identifiers where comparable. Overlapping records that remain plausible trigger review. An embedded policy without verifiable period dates also triggers review. The rules implement the supplied synthetic contract. Use `--contract PATH` to point to another copy of that Markdown. A missing clause or a changed passage for a rule in use prevents a decision.

The source readers verify form, estimate and policy citations before handing over the compact EvidenceStore. The arbiter has no file reads. It checks the evidence fingerprint, citation IDs and score bounds before making a decision. The fingerprint detects changes to facts during this local handoff. Decision output is not an input format for untrusted external assessment.

Risk signals describe what the handler must verify. An estimate that predates an otherwise plausible declared collision contributes `0.75`. A material, comparable amount difference contributes `0.65`. Amount comparison requires common currency and an explicit common repair scope, checks known vehicle information and estimate chronology, and defers amounts with unclear fee treatment. The gap must meet both EUR 250 and 25% of the larger comparable amount. Each rule contributes at most once per dossier, scores are capped at 1, and scores of at least 0.65 trigger fraud review. These are prototype rules. The score is not a calibrated probability. A score of `0` with risk `unknown` means unresolved evidence. A score of `0` with risk `low` means the available facts support the selected disposition without a scored signal.

Missing and unreadable estimates generate distinct requests. Alternative totals are never added. Separately stated positive fees trigger a request to confirm inclusion and eligibility before payment. The scope vocabulary covers common English and French vehicle parts and positions. Unrecognized wording can require review. See the [decision evaluation](DECISION_EVALUATION.md) for the results and perturbations.

## Challenge materials

- [BRIEF.md](BRIEF.md) describes the project and scope levels.
- [ARCHITECTURE.md](ARCHITECTURE.md) explains the reference workflow and the EvidenceStore boundary.
- [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json) defines the EvidenceStore exchange format.
- [data/sample-claim](data/sample-claim/) contains the synthetic demonstration dossier.
- [data/synthetic-dataset](data/synthetic-dataset/) contains cases, policies, contract clauses, and evaluation references.
- [DATASETS.md](DATASETS.md) covers approved datasets and confidentiality. The kit recommends VehiDE for damage analysis. The images are distributed separately and the kit provides [download instructions](data/vehide/README.md).
- [EVALUATION.md](EVALUATION.md) and the [evaluator guide](EVALUATOR_GUIDE.md) define scoring and the common test procedure.
- [SUBMISSION.md](SUBMISSION.md), [COLLABORATION.md](COLLABORATION.md), and [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md) describe the submission, team branches, and expected measurements.

## Challenge requirements

The full prototype must validate an incoming dossier and analyze at least two modalities, such as a form and an image or a form and a document. It must record structured evidence, retrieve relevant contract clauses, score fraud risk with explainable signals, and issue a decision or refer the case for human review. It must handle a missing file, conflicting information, or invalid output and provide a demonstration, tests, and measured results. Teams document their technical choices, limitations, latency, and estimated cost.

The adjudicator receives only the EvidenceStore. Every decision assertion must cite an existing `evidence_id`. Invalid outputs must be explicitly rejected and remain observable. Keep secrets in a local `.env` file and use synthetic data for demos. Verify the license of any external dataset before using it and document it in the presentation.

A fully local implementation is acceptable. An LLM provider, Supabase for persistence, and Langfuse for tracing are optional services.
