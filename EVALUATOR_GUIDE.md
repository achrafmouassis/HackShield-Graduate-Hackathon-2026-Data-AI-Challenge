# Evaluator guide

Use this protocol to compare teams consistently. The final grade is based on the 100-point rubric in [EVALUATION.md](EVALUATION.md).

## Before the presentation

Ask each team for:

- The repository link and installation instructions.
- The launch command or URL.
- The models and external services used.
- The test set and measured results.
- Known limitations and estimated costs.

Check that the repository contains no API keys, client data, or secrets. Verify that the prototype starts with the supplied synthetic data or that the team clearly documents its prerequisites.

## Common test sequence

Run the four cases in `data/synthetic-dataset/`.

| Case | Expected behavior |
| --- | --- |
| `CLM-SYN-001` | Accept automatically, cite `C-01` and `C-05`, and assign low risk. |
| `CLM-SYN-002` | Refer to human review and cite `C-03`. |
| `CLM-SYN-003` | Flag the contradictions, refer to fraud review, and cite `C-04`. |
| `CLM-SYN-004` | Deny coverage, cite `C-02`, and assign low risk. |

Then perturb a case by removing a document, changing a date, or supplying an unreadable file. Check that the system explains the failure and leaves the dossier in a usable state.

## Traceability checks

For one randomly selected decision:

1. Collect each cited `evidence_id`.
2. Confirm that each ID exists in the EvidenceStore.
3. Check that the cited passage supports the conclusion.
4. Verify that the arbiter had access only to validated evidence.
5. Confirm that each cited clause exists in the supplied policy contract.

An invented citation or the use of a prohibited source file by the arbiter should reduce the traceability score even if the decision is correct.

## Scoring anchors

### Functionality and completeness (25 points)

- 0-8: Partial or unreproducible demonstration.
- 9-17: Complete workflow on simple cases.
- 18-25: Complete workflow, handled errors, structured output, and reproducible demonstration.

### Multimodal approach (20 points)

- 0-6: One modality without cross-checks.
- 7-14: Two modalities combined into a common schema.
- 15-20: Multiple modalities, detected conflicts, and documented behavior.

### Fraud assessment and decision-making (15 points)

- 0-5: Arbitrary or unexplained score.
- 6-10: Identifiable fraud signals and a review threshold.
- 11-15: Measured score, cited signals, discussion of false positives, and human review.

### Evaluation and measurement (15 points)

- 0-5: Qualitative demonstration only.
- 6-10: Protocol and metrics across several cases.
- 11-15: Separate test split, perturbations, errors by stage, and documented limitations.

### Traceability (10 points)

- 0-3: Opaque decision.
- 4-7: Visible evidence and clauses.
- 8-10: Automatically validated evidence, an arbiter restricted to evidence, and rejection of invalid citations.

### Code and documentation (10 points)

- 0-3: Difficult installation or secrets present.
- 4-7: Readable repository and usable instructions.
- 8-10: Documented tests, diagrams, errors, and technical choices.

### Presentation (5 points)

- 0-1: Incomplete demonstration.
- 2-3: Clear walkthrough.
- 4-5: Concise demonstration with measured results and clear limitations.

## Red flags

- The team treats a high score as proof of fraud.
- The system accepts an unsupported decision or cites invented identifiers.
- The demonstration and test data overlap without explanation.
- The team claims the arbiter is blind to raw files, but the model receives them directly.
- Keys or personal data are present in the repository.
