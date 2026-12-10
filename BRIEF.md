# VeriClaim challenge brief

## Problem

Processing an insurance claim involves cross-checking photos, forms, documents, and sometimes an audio recording. The goal is to speed up the review while keeping every conclusion verifiable.

## Mission

Build a prototype that turns an automobile claim into a decision record.

1. Validate the incoming dossier.
2. Analyze at least two types of information, as specified in the organizer email.
3. Record the conclusions in a structured EvidenceStore.
4. Identify the relevant policy clauses.
5. Calculate an explainable fraud-risk score.
6. Produce a decision and, where possible, a draft letter.
7. Route ambiguous or high-risk cases to a human.

## Three levels

### Basic

One end-to-end modality, a simple decision, and quantitative measurements.

### Recommended intermediate level

Two modalities, an EvidenceStore, retrieval-augmented generation for policy clauses with citations, a basic fraud score, and at least one case that requires human review.

### Advanced

A multimodal workflow, parallel orchestration, an arbiter restricted to validated evidence, a review portal, and an evaluation dashboard.

## Demonstration

Each team should show a straightforward case and an ambiguous or suspicious case. Show the evidence used, the decision, the fraud score, and the known limitations.
