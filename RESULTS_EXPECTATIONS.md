# Expected results

Each team should produce readable, measurable outputs. Teams can choose their models and LLM providers. The output format and the following checks should be observable.

## Minimum output

Each team repository should include an example at `results/example-decision.json` or show equivalent output in the demonstration. The following JSON illustrates the expected fields.

```json
{
  "claim_id": "CLM-SYN-001",
  "decision": "covered",
  "route": "automatic",
  "fraud_score": 0.12,
  "fraud_signals": [],
  "eligible_amount_eur": 1550,
  "citations": ["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"],
  "confidence": 0.91,
  "needs_human_review": false,
  "explanation": "The collision is covered. The eligible payment is the EUR 1850 estimate minus the EUR 300 deductible."
}
```

Teams may use different field names if they document their schema. Required information includes the claim ID, decision, route, fraud risk, cited evidence, and confidence.

## Minimum tests

Test all four cases from `data/synthetic-dataset/`.

| Case | Expected result |
| --- | --- |
| `CLM-SYN-001` | `covered`, automatic, low risk, with the deductible applied. |
| `CLM-SYN-002` | Human review because important evidence is missing. |
| `CLM-SYN-003` | Fraud review with flagged contradictions. A referral is not a finding of fraud. |
| `CLM-SYN-004` | `not_covered` with the exclusion clause cited. |

## Metrics to request

### Decisions and routing

- Decision accuracy on the test set.
- Precision for automatic routing and human review.
- Abstention and human-review rate.
- Rate of decisions without a valid citation, which should be zero.

### Fraud

- Precision, recall, and F1 when labels are available.
- Confusion matrix.
- Score distribution and review threshold.
- Examples of false positives and false negatives.

### Extraction and evidence

- Exact match or precision and recall for extracted fields.
- Rate of citations that resolve to evidence in the EvidenceStore.
- Rate of citations that actually support the conclusion.
- Count of schema errors and regenerated outputs.

### Operations

- Mean and p95 latency per dossier.
- Failure rate per agent.
- Estimated cost per dossier.
- Behavior when an image, document, or model is unavailable.

## Suggested review thresholds

Use the scoring rubric for the final grade. These guidelines help interpret the results.

- 100% of citations should resolve to existing evidence.
- 100% of ambiguous cases should be eligible for human review.
- Present fraud signals as reasons for review.
- Measure results on cases excluded from prompt tuning.
- Consider traceability when comparing systems with different processing times.

## Code to review

During the presentation, ask to see:

- The EvidenceStore Pydantic or JSON schema.
- The validator that rejects nonexistent citations.
- The orchestration code that handles errors and human review.
- The fraud-score calculation and its signals.
- Automated tests for the four cases and at least one perturbation.
