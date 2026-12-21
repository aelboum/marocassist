# Assistant answer evaluation report (template)

Copy to `docs/phase-4/eval/<YYYY-MM-DD>-<provider>.md` for each staging run
with a real provider. The CI structure run (fake gateway, recorded answers)
writes the same tables to the job summary of the integration job.

## Run

| Field | Value |
|---|---|
| Date | |
| Environment | staging |
| Provider and model (alias `ma-chat`) | |
| Template version | `answer_v1` |
| Content version | |
| Golden set | `backend/tests/fixtures/assistant/answers.json` (commit) |
| Token budget (`--max-tokens`) and SaaS-OS quota | |
| Operator | |

Command:

    python -m marocassist.assistant.eval_run backend/tests/fixtures/assistant/answers.json \
        --tenant-id <staging tenant> --user-id <its owner> --max-tokens 20000 \
        --report docs/phase-4/eval/<file>.md

Preconditions: the eval fixture content is published on staging; the user
has turned the AI assistant on; the tenant has a SaaS-OS token quota or
budget. The script refuses `ENVIRONMENT=production`.

## Results

Paste the script's markdown here: the metrics, then one row per case (ids
and codes only, never question or answer text).

The CI thresholds (correct ≥ 0.9, language 1.0, refusal correctness 1.0)
are the target. A staging run is reported, not gated.

## Findings

| Case | What happened | Action (template, content, checks) |
|---|---|---|
| | | |

## Sign-off

Reviewed by: … on …
