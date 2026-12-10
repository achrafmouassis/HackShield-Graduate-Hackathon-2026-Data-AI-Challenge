# Submission checklist

## Deliverables

- [ ] Readable repository with installation instructions.
- [ ] Prototype that can process at least one complete dossier.
- [ ] EvidenceStore schema or contract.
- [ ] At least one decision with verifiable citations.
- [ ] Fraud-risk score and an explanation of its signals.
- [ ] Error or human-review example.
- [ ] Evaluation protocol and measured results.
- [ ] System limitations, cost, latency, and risks documented.
- [ ] A 5- to 8-minute presentation.
- [ ] Repository free of personal data and secrets.

The organizer email also requires a PDF report describing the implementation and results. The code and relevant files belong on the team's branch in its fork. See [COLLABORATION.md](COLLABORATION.md).

## Demonstration format

1. Present the incoming dossier.
2. Show the specialist outputs.
3. Show the EvidenceStore and evidence IDs.
4. Display the decision, citations, and fraud-risk score.
5. Run a degraded case and explain the expected behavior.

## Questions for the presentation

- Which parts are deterministic and which parts are probabilistic?
- How do you prevent the arbiter from accessing raw source files?
- How do you detect an invented citation?
- Which cases require human review?
- What did you measure, and which errors remain unmeasured?
