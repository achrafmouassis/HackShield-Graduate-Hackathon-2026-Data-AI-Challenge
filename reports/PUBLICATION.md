# Team orbit publication checklist

## Candidate scope

Verified base branch `BRANCH_orbit` starts at `238ebff55aa6181d80c70be5bc0d9f0fb3fd90ee`. Keep the tracked organizer kit and product files from that branch. Review the following exact changes for the jury candidate.

```text
.gitattributes
README.md
INDEPENDENT_EVALUATION.md
PHOTO_EVALUATION.md
demo.py
evaluation/audit.py
evaluation/holdout_plan.json
evaluation/live_demo.py
evaluation/prepare.py
evaluation/run.py
experiments/prepare_vehide.py
experiments/run_photo_experiment.py
experiments/vehide-v1-split-ids.json
tests/test_demo.py
reports/Recorded-Evaluation.json
reports/VeriClaim-Final-Report.pdf
reports/PUBLICATION.md
```

`Recorded-Evaluation.json` is the portable, verbatim metrics summary of the original frozen run. It has no machine-specific source paths. The checked-in label plan and evaluation scripts recreate the synthetic inputs, raw decisions and citation audit on the jury's machine. The original historical run remains available locally in `results/task5/`. Regenerate into a new output directory.

## Files to keep local

- The existing planning PDF at `output/pdf/VeriClaim-Execution-Plan.pdf`.
- `.venv/`, the separate vision environment, Python caches and local setup or debug logs.
- Kaggle credentials, tokens, `.env` files and any machine-specific settings.
- VehiDE archives, extracted imagery, overlays, thumbnails, generated labels, start weights, fitted checkpoints and training runs. The candidate includes the split ID list as text.
- `results/task5/`, `results/task5-replay/` and subsequent reruns. They can contain machine-specific paths and regenerated artifacts. Publish the portable summary listed above.
- Clean-copy verification logs and the temporary PDF generation and rendering files.

## Publication

The correction candidate is based on the published draft `677a9e3bafba2830f153ada22870f44d106cdedc`. Review these local changes before the next publication.

```text
arbitration.py
claim_assessment.py
document_facts.py
evidence_store.py
tests/test_decision.py
tests/test_document_evidence.py
evaluation/check_corrections.py
evaluation/correction_cases.json
README.md
INDEPENDENT_EVALUATION.md
CORRECTION_EVALUATION.md
reports/PUBLICATION.md
reports/VeriClaim-Final-Report.pdf
```

Confirm both registration email addresses and review the final report title page and status before uploading the report. Achraf Mouassis and Omar Hansali own the commit and push to the fork. Select the named files explicitly. After GitHub publication, verify the remote commit from a new clone by following the README, running the tests and terminal demo, refreshing a changed dossier and opening the PDF.
