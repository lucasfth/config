# AAR procedural learning

Source-only implementation of AAR evidence → reviewed patterns → scoped skill
candidates → evaluation → operator review. There is no autonomous publication,
activation or model invocation in the cycle command. Muninn stores evidence and
handoff notes; Volundr owns reviewed reusable procedures.

## Components

| Component | Contract |
| --- | --- |
| `extract.py` | Bounded candidate extraction; private external state; no vault writes |
| `patterns.py` | Current-source/skill evidence checks, recurrence and diagnosis |
| `review.py` | Hash-bound existing-skill body diff; no writes or approval |
| `evaluate.py` | Captured-run comparison; failed calls never count as answers |
| `cycle.py` | Connect reviewed findings and supplied candidates; preserve immutable receipts |
| `cron.py` | Private extraction receipt, count-only output and honest partial-failure exit |
| `harness_failures.py` | Offline session-history miner; redacted regression candidates and count-only trends |
| `evaluate_hermes.py` | Explicitly budgeted native scratch-profile evaluation only |
| `fixtures/pilots.json` | Public development cases, never an untouched acceptance set |
| `tests/` | Fixture-only tests, including actual transport and CLI boundaries |

Hugi's native evaluation runner remains under `configs/pi/` because it imports
that harness's SDK. Its startup hook consumes installed skills rather than
`tech/learning/*` lesson supplements. A Muninn handoff in that folder is historical
implementation evidence, never automatically promoted instructions.

## Entry points

From `configs/volundr/`:

```sh
python3 -m learning --help
python3 -m learning extract --config /private/extraction.json
python3 -m learning cron --config /private/extraction.json
python3 -m learning mine-harness --config /private/miner.json
python3 -m learning cycle --vault /private/vault --state /private/aar-state \
  --skills /private/volundr --findings /private/reviewed-findings.json \
  --candidates /private/candidate-files.json
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s learning/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 learning-layout.test.py -v
```

The findings array's fields and evidence rules are in `patterns.py`. Candidate
files are a JSON object mapping an existing skill target to an absolute private
candidate path. Do not supply a shell command, approval token or model-authored
review reference. At most three supplied candidates are allowed per cycle.

For `loki_job.py learning`, an explicitly configured private
`learning_cycle_config` names JSON with exactly `mode`, `vault`, `state`, `skills`,
`findings` and `candidates`; paths must be absolute and mode must be
`reviewed-inputs-only`. This adapter is opt-in; no scheduler is created.
The config cannot establish trust merely by calling itself reviewed. An operator
must inspect the supplied findings and incident identities first.

## Harness-failure candidates

To opt into mining on an enabled extraction config, add `harness_failures`:

```json
{
  "state": "/private/aar-state",
  "vault": "/private/muninn",
  "harness_failures": {
    "hermes_db": "/Users/gimle/loki-data/live/hermes/state.db",
    "pi_sessions": "/Users/gimle/.local/share/huginn-pi/agent/sessions"
  }
}
```

For a no-provider dry run, use this config with `mine-harness` and a fresh
private scratch `state`. It never invokes AAR extraction. The existing enabled
`cron` command embeds the same count/status report in its single JSON line;
miner skips do not change extraction status or exit codes. A standalone scan
returns nonzero if either source was skipped. No job is installed or changed.

First run backfills visible history. Later runs read Hermes rows past the last
message ID and complete Pi lines past each file’s byte offset. Private atomic
`state/harness-failures/{loki,hugi}.json` checkpoints contain candidates, hashed
stream state and aggregate counts. No transcript excerpts are copied verbatim:
the miner emits only fixed diagnostic lines and checks them with the privacy gate.
A missing/unreadable source does not advance its checkpoint. The tool × model
rates are separate per harness: explicit failures over observed results,
excluding designed work coordination rejections, over the last seven complete
UTC days versus the previous seven. `—` means one window has no denominator.
The `patch` totals cover all observed history, not just those windows.

A mined record stays `candidate`. To include one in an acceptance suite, review
it outside the miner, copy it with its ID and provenance into a separate
schema-1 suite, author a sanitized `prompt` and nonempty `expected` claims, and
set `operator_reviewed: true` on the copied case. `evaluate.compare` rejects
unreviewed mined cases. The flag is a manual gate, not authentication or proof
of holdout isolation; it does not run providers or authorize publication.
Existing public pilot fixtures are unchanged.

Signals are heuristic: Hermes attributes calls to its session model; Pi uses
the emitting assistant’s model when linked. Only recorded results count.
A retry case requires three distinct linked single-call attempts with the same
tool and arguments, without an intervening result or user turn that breaks the
streak. Missing patch arguments are argument failures, not mismatches.
Wording-based completion/correction detection can miss or misclassify events.
Checkpoints assume append-oriented histories; old edits, branches and deletions
are not retroactively reconciled.

The nightly line carries counts, patch totals and only the five worst tools
(at least 20 calls, retired `work_*`/`conduit_*` tools excluded); the full rate table is in `harness-failures/last-report.json`
in private state.

## Receipts and safety

A successful cycle rechecks exact source hashes, evidence quotes and target skill
bytes. It writes `cycles/<sha256>.json` and an atomic `last-cycle.json` pointer in
external private state. Repeating unchanged input reuses the identical receipt;
changed or invalid evidence cannot overwrite the last good pointer. Public/job
output contains only counts and status, not note paths or diff text.

The cycle does not edit the canonical skill, source AAR, Muninn index or live
profile. A receipt hash establishes integrity, not who reviewed it or whether a
patch is safe. Semantic review, native behavior/trigger checks, publication,
config pin, delivery and fresh-consumer verification remain distinct gates.

The package entrypoint is `python3 -m learning cron`; an installed wrapper, if
any, is deployment state recorded outside this repository. The entrypoint preserves
raw extraction results only in external private run receipts and prints a single
count/status JSON line. Unexpected
errors expose only their type; partial failure and attempted guidance/skill/archive
mutation fail closed. CLI subprocess tests exercise the disabled and malformed
configuration paths without model calls.

Oversized eligible session paths are deferred before any provider call. The
24,000-character / 96,000-byte guards remain; no prefix is submitted as a full
source. A streaming full-file SHA-256 and byte count identify each deferred
version in external private `manual-review.json` (schema 1, `records` keyed by
entry ID). This queue contains metadata, not source bodies or extracted lessons,
and is separate from the unchanged proposal ledger. Atomic queue persistence must
succeed before provider calls; unreadable/corrupt state is an error, not success.

An unchanged repeat reuses the queue entry; a changed oversized version adds a
new entry without deleting history. Every current oversized source is listed in
the run receipt's `deferred` array, even on repeated runs. If no runtime errors
occur, cron exits zero with `manual-review-required` and a public deferred count,
not `complete`. Provider/parsing/I/O/boundary errors still exit nonzero, including
when deferred work coexists. Historical queue entries are not automatically
resolved or archived; current run receipts show which versions remain deferred.
A bounded revision is reconsidered normally, subject to the existing model-call
budget. Operators must review the full source separately; queue entries are not
approval, obligations reconciliation, guidance, or evidence of completed extraction.
Large files are queued before checking an AAR heading, so these are eligible
session paths requiring review, not assertions that each contains an AAR.

The root compatibility adapter supports existing `aar_learning.nightly` wrappers.
Legacy promotion and direct-filesystem archival are intentionally absent. Copying
that shim without `learning/` is an incomplete migration. Do not run the historical
full installer or revive Dreaming to activate this package.

See [`STATUS.md`](STATUS.md) for current verification,
failed experimental runs, private evidence locations and open deployment gates.
