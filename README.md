# Quarterly UAR Agent

An agent that runs a quarterly user access review and packages the result as a signed evidence bundle.

## Design rule

The model never computes a number. Deterministic Python tools produce every count; the model routes to the right tool and writes the narrative. Every figure in the narrative appears verbatim in a tool result recorded in the manifest.

## What it does

Given a system access export, an HR roster, and an access review schedule, the agent runs three phases:

**Execute.** Calls `tools/access_reconciliation.py` to find accounts with no matching active employee record, and `tools/expiration_checker.py` to flag reviews that are overdue or approaching their due date. Both write CSV.

**Narrate.** The model receives the counts as tool results and writes a plain-text summary.

**Package.** Writes an evidence bundle to `evidence/<period>-<system>/`:

| File | Contents |
|---|---|
| `access_exceptions.csv` | Accounts with no matching HR record |
| `access_review_status.csv` | Review items by status, sorted by urgency |
| `manifest.json` | Timestamps, model, SHA-256 of every input, every tool result, the narrative |
| `messages.json` | The full conversation, every request and result in order |
| `SHA256SUMS.txt` | Hash of every file above |

The directory is then archived and signed with Cosign keyless.

## Verify it yourself

Check bundle integrity:

    sha256sum -c SHA256SUMS.txt

Check the signature:

    cosign verify-blob evidence/<period>-<system>.tar.gz \
      --bundle evidence/<period>-<system>.tar.gz.bundle \
      --certificate-identity "<email>" \
      --certificate-oidc-issuer "https://accounts.google.com"

Appending a single byte to the archive causes verification to fail.

## Setup

    pip install anthropic python-dotenv

Create `.env` in the project root:

    ANTHROPIC_API_KEY=sk-ant-...

Then:

    python uar_agent.py

## Documentation

`ENCYCLOPEDIA.md` documents every component in depth: the tool schema, the dispatch layer, the agent loop, the evidence bundle, and the defects found and fixed during the build.

## Tests

    pytest

Nine tests covering the decision logic in both tools: exception detection, status classification including boundary cases, and sort order. The functions that read and write files are not covered.

## Limitations

Prototype on synthetic data. Not used in a live engagement and not peer-reviewed.

Signing happens locally, so the certificate identity is a person rather than a pipeline. Signing in CI, where the identity is the workflow itself, is the stronger pattern and has not been applied here yet.

Two of the ten tools in the toolkit are wired in. The rest still take hardcoded paths.

Tests cover the decision logic in the two tools only. File reading and writing, the agent loop, and evidence packaging have no automated tests.

The narrative is model-generated and needs a human read before it goes anywhere. The pipeline checks provenance, not sense.