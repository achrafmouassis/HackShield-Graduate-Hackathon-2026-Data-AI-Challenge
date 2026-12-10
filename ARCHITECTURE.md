# Reference architecture

```text
Incoming claim
    |
    v
Validation -> Classification -> Deterministic orchestrator
                                 |        |        |
                                 v        v        v
                           Image agent  PDF agent  Form/audio agent
                                   \      |      /
                                    v     v     v
                                    EvidenceStore
                                          |
                         +----------------+----------------+
                         v                                 v
                    Policy reasoner                 Fraud aggregator
                         |                                 |
                         +----------------+----------------+
                                          v
                                   Consistency auditor
                                          |
                                      Blind arbiter
                                          |
                                 Decision or human review
                                          |
                                     Outcome letter
```

## Architecture rule

The coordinator uses code to determine the steps, retry behavior, and error states. The language model must follow the predefined checks.

## EvidenceStore boundary

Specialists read the source material for their roles and write structured evidence. The arbiter receives only the validated EvidenceStore. The minimum test runs the arbiter with the raw files unavailable.

## Minimum error states

- `invalid_input` indicates an incomplete dossier or an unsupported file type.
- `low_quality` indicates an unusable image, audio recording, or document.
- `extraction_failed` indicates a failed or partial extraction.
- `citation_invalid` indicates that the cited evidence is missing from the EvidenceStore.
- `needs_human_review` indicates ambiguity, high risk, or insufficient confidence.

## Technology options

Python, Pydantic, FastAPI, pytest, Next.js, and TypeScript are recommended choices. LiteLLM, Transformers, Supabase, and Langfuse are optional. Reproducible local solutions are acceptable.
