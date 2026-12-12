# Information and Evidence Storage — implementation plan and acceptance criteria

**Decision** [D-018](DECISIONS.md#d-018--information-and-evidence-storage), approved by the owner on 2026-12-12 including amendments A–D. **Module status** completed and `approved`. The project owner approved all five tasks at validated checkpoint `df2c013` following the final independent review. HTTP Acquisition is approved at baseline `74c0738`. The implementation began at `d0ce6e9` after explicit owner authorization.

After separate explicit owner authorization, execute Tasks 1–5 in order under one `/goal`. Use the validation matrix and completion checklist for implementation and independent review. No intermediate approvals are required for routine decisions. Stop at `awaiting_review`. Only the owner can approve the module.

## 1. Purpose and boundaries

Preserve each acquired result for independent retrieval, verification and later offline use. Follow D-002, D-003, D-005 and D-012 through D-017. Keep HTTP behavior, storage, presentation and future analysis separate. Use Python 3.11+, the standard library and the existing transport. No new dependencies.

| Baseline integration point | Required behavior |
| --- | --- |
| `acquisition.py`, `fetch.py` | Keep D-017 selection and outcomes. The selected response follows the baseline rule that a later usable response replaces the earlier one. With saving enabled retain references to all returned exchanges, including unsuccessful attempts with observations, their hop indexes and per-exchange missing reasons. Keep the selected exchange index separately. |
| `http_transport.py` | Supply available runtime provenance as plain Python values. Preserve parsed observations and retained bytes. Keep native objects and exceptions in the adapter. |
| `fetch_cli.py`, `batch.py` | Carry request settings and input identity through completion. Use the main completion consumer as a single writer for the invocation. Persist before emitting, then release completed data. Keep bounded queues and allow filesystem backpressure. |
| `acquisition_output.py`, `contracts.py` | Persist structured observations before presentation. Reuse redaction, sanitization, safe body rendering and JSON conventions for reports. Never reconstruct evidence from stdout. |
| `cli.py`, `config.py` | Add argparse dispatch for offline evidence commands. Keep persistent TOML settings unchanged. Configuration replacement semantics are unsafe for immutable records. |

Only extend acquisition as needed for ordered history, provenance, request association and storage scheduling. Preserve per-hop authorization, address pinning, cross-origin header stripping, prompt rules, TLS, deadlines and cumulative budgets. No new requests, retries or duplicate body copies for the selected response. Keep the public `http_acquisition` schema "1" with an optional receipt only when saving. Without saving, retain existing behavior and resource profile.

## 2. Record contract

One invocation has a random UUIDv4 run ID. Each acquisition result, including duplicates, cancellations with results, failures before transport and partial responses, gets an independent record when saved. Use UUIDv4 evidence IDs, exactly 32 lowercase hexadecimal characters for both IDs. Digests identify bytes, never acquisition identity. Use a flat trusted root so copying one record or looking up its ID requires no mutable run index.

```text
evidence/
  3f0be580e1904e2c8d61f937ced335ce/
    manifest.json
    manifest.sha256
    bodies/
      000000.bin
      000001.bin
  .pending-<random-id>/
```

Use generated, zero-padded decimal hop names. Omit absent artifacts. Records without bodies need no bodies directory. No paths derived from URLs, headers or server filenames. Each explicitly fetched resource uses the same format regardless of content type.

### Manifest version 1

Store bounded UTF-8 JSON. Define versioned fixtures before freezing the codec. Required information follows.

| Fields | Meaning |
| --- | --- |
| `kind`, `schema_version` | `http_evidence`, string `"1"`, versioned independently of CLI results |
| `evidence_id`, `run_id`, `input_index`, `completion_index` | Record, invocation, original input position and completion position. Preserve duplicate targets even when results arrive out of order. |
| `saved_at`, `producer`, `metadata_policy` | UTC preparation time, Soral/Python/PycURL/libcurl/TLS backend versions and reliable capabilities where available, full acquired metadata policy |
| `request` | Original URL, configured method, User-Agent, ordered configured headers, effective connection and transfer timeouts, body/header limits, redirect mode and limit, private access and TLS verification settings |
| `acquisition` | Original outcome, UTC `started_at`, `elapsed_ms`, selected exchange index or null, optional structured error with stable code, message, phase and applicable hop index |
| `exchanges` | Ordered observations with hop index, requested/effective URLs, observed method and sent headers, remote IP, HTTP version, status, ordered interim/final/trailer blocks, completion, counts, TLS, timings and body descriptor |
| `redirects` | Ordered source exchange links, source URL, status, proposed destination, decision and reason. Link next observations only when present. |
| `missing` | Document-relative JSON Pointer reasons for null observations. Preserve `unsupported`, `unavailable`, `not_applicable` and any source `redacted` reason. Never apply presentation masking when saving. |

Use explicit UTC offsets, numeric timing precision and ordered header pairs preserving duplicates. Distinguish settings from observed values. Preserve TLS verification, protocol, cipher and certificate SHA-256 observations where available. Preserve cumulative per-exchange connect, TLS, first-byte and total milliseconds. Keep transferred, decoded and retained counts separate, plus header bytes encountered and retained. Empty arrays, zero, false and empty bytes are observations. Missing transport information stays unavailable. Capture no unrelated environment, credentials, raw argv, machine identifiers or absolute working paths.

Preserve followed, declined, unfollowed, invalid, blocked and limit decisions. A proposed destination does not prove a connection. Never invent a response for rejection before transport. A complete earlier 302 can coexist with an overall failed policy rejection or a partial acquisition after a later timeout. Preserve both facts and the original D-017 precedence.

### Artifacts and fidelity

For retained bytes `abc`, an example descriptor is

```json
{
  "path": "bodies/000000.bin",
  "representation": "decoded",
  "retained_bytes": 3,
  "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
  "complete": true
}
```

Persist exactly the bytes retained after libcurl content decoding. Never normalize text, rewrite, decode again or infer size from Content-Length. Preserve a zero-byte file and its digest for observed empty bytes (including HEAD and zero retained bytes after cutoff). Use null with a reason for absent observations. A prefix has its own size and hash with exchange completion false. This digest covers only the retained bytes. Store an interrupted trailer's incomplete state even when the entire body appears present.

Headers are parsed and can be normalized by libcurl. Encoded counts may be unknown after interruption. HTTP/1.1 is the validated acquisition path. TLS protocol and cipher are currently unsupported and fingerprints depend on the backend. Evidence cannot reconstruct raw wire traffic, prove browser execution or establish that a 403 target was removed.

Allow compatible optional additions, preserve unknown optional data as inert data and version incompatible changes. Reject unsupported versions explicitly. Never migrate or rewrite records on read.

## 3. Safety, publication and verification

### Privacy and trust

Explicit `--save` preserves **all available acquired metadata without presentation redaction** and exact retained bodies. This includes URL components, redirect targets, configured and observed headers and cookie values. Use one storage policy. Saved evidence may contain credentials, cookies, tokens, personal information and other sensitive content. Emit one brief privacy warning on stderr for a saving invocation, independent of the configurable D-005 notice and D-013 security warnings. Example warning:

```text
Soral saves unredacted metadata and bodies. Evidence may contain credentials and personal data.
```

Keep the raw data private, including staging files. Apply D-017 redaction and terminal escaping to all ordinary output, diagnostics and prompts, including offline reports. No raw metadata export option. Explicit body disclosure can reveal secrets. Ordinary paths and allowlisted values can also contain undetected secrets.

Assume a trusted OS, runtime, account and parent of a local user-controlled root. Protect against hostile remote input, crafted records, accidental overwrites, concurrent Soral processes, resource exhaustion and interrupted writes. A compromised account, administrator, malicious filesystem or replacement of data and digests together exceeds this trust model. Permissions provide no encryption. Hashes check consistency and cannot authenticate origin, clock, identity, server trust or chain of custody.

### Filesystem rules

- Linux first. Create directories privately (0700) and files privately (0600) from creation. Validate ownership and private permissions of existing roots and controlled objects. Reject unsafe roots without changing unrelated permissions.
- Use anchored directory descriptors, no-follow and exclusive creation semantics. Reject symlinks through controlled paths, traversal, absolute manifest paths and invalid IDs. Validate opened descriptors with fstat. Require regular single-link files. Prevent blocking or unsafe access to FIFOs, sockets, devices and unexpected directories.
- Derive expected paths from validated indexes and compare manifest references. Never follow a manifest-supplied arbitrary path. Apply equivalent protections on reads. Preliminary pathname checks alone cannot secure concurrent changes. Fail closed where required primitives are unavailable.

### Publication and recovery

1. Validate options and safely establish the root before network activity. Create a private exclusive staging directory inside that root.
2. Size the entire record against both limits before publication. Write artifacts exclusively, hashing in bounded chunks. Check short writes. Write the exact serialized manifest and a fixed-format SHA-256 digest of its bytes in `manifest.sha256` with no supplied filename.
3. Flush and sync files and relevant directories. Publish atomically on the same filesystem without replacing any existing destination. A replacing rename alone is insufficient. An equivalent approved alternative reserves the final directory exclusively and writes a validated atomic completion marker last. Document the selected protocol and require readers to honor it.
4. Sync the parent where supported before acknowledging the save. Report publication or durability uncertainty explicitly. Never claim a confirmed save on uncertain completion. Reject saves rooted at a published record or one of its descendants before probing or creating storage there. Published records stay immutable.
5. Identify staging or unfinished data separately. Exclude it from saved listings and report it during verification. Do not auto-delete or recover abandoned records from previous invocations. Preserve previously published records across failures and interruption. Document local filesystem and power-loss limitations.

### Reader contract

Expose small transport-independent operations for ID lookup, enumeration, validated metadata, exchange selection, verified retained bytes and integrity state. These form the future offline consumer boundary. Never execute, extract, launch, resolve or fetch stored content. Offline operations must work without PycURL.

Bound manifest reads before parsing. Check the digest of the same manifest bytes parsed. Reject invalid UTF-8, duplicate keys, non-finite numbers, excessive structure, invalid required types, inconsistent IDs, references, outcomes, counts or completion flags. Validate expected file membership, paths, sizes and digests. Distinguish missing, changed, unsafe, unreadable, unsupported, malformed and unfinished records. A valid partial acquisition can pass integrity verification.

Use the same version 1 semantic checks before publication and when reading. Match terminal errors to the phase, exchange or unobserved attempt, and final redirect decision. A recorded TLS verification failure belongs to an incomplete HTTPS exchange under verification-enabled settings with a matching terminal error. Header blocks follow observed interim, final and trailer order. A rejected status line may end an incomplete history. Parsed fields provide a lower bound for header counts. Earlier exchanges consume the invocation's acquisition limits. A body-limit stop fills the remaining retained budget and may observe more decoded bytes in its last callback. Other interruptions retain all delivered body bytes. A header-limit stop reports encountered bytes beyond the remaining header budget and preserves complete header lines that fit.

**Verified consumption invariant.** For both `show --body` and the internal reader, deliver only the exact bytes checked against the expected size and SHA-256. For small artifacts hash and release the same immutable buffer after success. For larger artifacts stream bounded chunks into a private bounded temporary snapshot while hashing the same chunks, verify size, EOF and digest, then consume that protected snapshot through the retained handle. Apply a reader-controlled temporary snapshot ceiling of 1 GiB per read operation by default, configurable with `--max-read-bytes BYTES` for body display. Check the ceiling before creating the snapshot and throughout copying. Handle exhaustion safely and clean up on failure or cancellation. Never expose unverified chunks, independently reopen the original or rely on rewinding a mutable original. On failure release no body. Apply escaping or Base64 only to verified input, with bounded formatting. An artifact that exceeds the snapshot ceiling is rejected before any body bytes are disclosed. Verification alone hashes incrementally without a snapshot and can check larger artifacts. Listing reads bounded metadata only and must never claim full verification.

## 4. CLI, scheduling and operational results

The examples use illustrative URLs and IDs.

```sh
soral fetch https://example.invalid/ --save ./evidence --format json
soral fetch --input targets.txt --concurrency 5 --save ./evidence --format jsonl
soral fetch --input - --save ./evidence --max-save-bytes 1073741824 --format jsonl
soral evidence list ./evidence
soral evidence list ./evidence --run 64eda36c5c43405282279ea20121e947 --format jsonl
soral evidence show ./evidence 3f0be580e1904e2c8d61f937ced335ce --verbose --format json
soral evidence show ./evidence 3f0be580e1904e2c8d61f937ced335ce --hop 0 --body
soral evidence verify ./evidence 3f0be580e1904e2c8d61f937ced335ce
soral evidence verify ./evidence --format jsonl
```

- Only `--save DIRECTORY` enables persistence. `--max-save-bytes BYTES` requires saving. No persistent storage key or automatic history. Preserve `--verbose` and `--body` as presentation controls.
- All commands support text, JSON and JSONL. Follow D-014 stream, color, NO_COLOR and prompt rules. Send diagnostics and warnings to stderr. No active warnings or prompts offline. Use versioned kinds for offline machine results, a single object for one result, streamed arrays for collections and one flushed object per JSONL result. Preserve acquisition batch headings and dividers.
- Add a compact text receipt and optional `evidence` object only for requested saves. Success includes `status=saved`, full `id`, `run_id` and evidence `schema_version`. Failure includes `status=failed` and separate typed `error` with stable code and fixed safe message. Omit local paths. Keep acquisition outcome and error intact.
- Use storage error categories covering unavailability, permissions, unsafe paths, full disk, limits, collision, writes and publication. Continue after isolated record failures. Never repeat network requests to repair evidence.
- `list` streams one compact text block per record, optionally filtered by run. Lead with redacted original URL and full ID. Include outcome, selected HTTP status when available, retained body size and acquisition timestamp. Distinguish absent and zero sizes. Report inaccessible or malformed records. No global sort requirement.

```text
https://example.invalid/
  Evidence ID      3f0be580e1904e2c8d61f937ced335ce
  Outcome          complete
  HTTP status      200
  Retained bytes   12840
  Started (UTC)    2026-12-12T14:05:13Z
```

- `show` defaults to the selected exchange. Support `--hop`, history in verbose and structured output, identity, provenance, historical outcome and accurate integrity scope. Verify the manifest before trusting metadata and enforce verified consumption before body disclosure. Use safe terminal text and labeled Base64 for binary output and JSON/JSONL per D-017. With `--hop`, summary status and retained bytes refer to the requested hop. The acquisition fields preserve the historical outcome and selected exchange. A snapshot read fault after JSON or JSONL delivery starts closes the same object with a typed error and `body.delivery_complete=false`. `body.delivered_bytes` counts the verified prefix already emitted. The command exits 1.
- If snapshot cleanup fails after the structured result is complete, keep that result on stdout, report the cleanup failure on stderr and exit 1.
- `verify` checks one ID or the entire root. Emit `evidence_verification` version "1" with evidence ID when available, status, manifest result, artifacts checked and typed errors. Continue across independent invalid records.

### Budgets and stopping

Default to **1 GiB (1,073,741,824 bytes)** per invocation, configurable via `--max-save-bytes`. Enforce **4 MiB (4,194,304 bytes)** per serialized manifest for writes and reads. Count actual retained artifacts and serialized metadata including digest payload. Filesystem allocation overhead and other processes are outside this accounting. Handle real I/O failures independently. Never silently truncate a record to fit. An oversized manifest alone is a record failure independent of invocation budget exhaustion.

Use a single writer and bounded outstanding work. Preserve D-017 duplicate handling, input order for scheduling, completion order for output and JSONL flushing before stdin EOF. Decide each save before emitting its receipt. Never buffer an entire batch.

- Accept an exact fit. On zero remaining budget or the first record that cannot fit the remaining invocation budget, stop scheduling new acquisitions immediately. Do not wait for more stdin or dispatch prefetched targets. Signal the input producer to stop separately from active-transfer cancellation.
- Leave active acquisitions running. Drain their results in completion order. Check each against the actual remaining budget. A smaller result may still fit after a larger one fails. Never resume scheduling. Preserve all published records.
- Report each unsaved acquisition with its reason (budget failures use `storage_limit`). Explicitly explain a budget scheduling stop on stderr, including when the triggering record was saved exactly. Never fabricate results, counts or completion claims for unprocessed input. Close JSON arrays normally.
- Ctrl+C retains D-017 cooperative cancellation and precedence. Preserve available results and attempt saves within budget. Malformed streaming input already detected retains exit 2 after started work reports. Ignore input errors from the producer after the scheduling stop.

### Exit semantics

| Situation | Exit |
| --- | --- |
| Fetch without saving | Existing D-017 behavior |
| Saved single acquisition | Complete 0, failed 1, partial 3 |
| Storage preflight operational failure or failed single save | 1 |
| Batch entirely complete and saved, input exhausted | 0 |
| Batch all acquisitions failed or all saves failed | 1 |
| Batch mixed effective outcomes, partial work or budget stop short of completing input with some successful work | 3 |
| Invalid arguments, configuration or input | 2 |
| Successful offline operation, including retrieval of historical failures | 0 |
| Offline missing record, integrity or operational failure | 1 |
| Mixed valid and invalid enumeration or verification | 3 |
| Batch or offline interruption | 130 |

Apply interruption and input precedence first. A failed save counts as an operational failure for aggregation. An exact fit alone does not invalidate a successful save. Never imply full batch success when a scheduling stop leaves input unprocessed or its completion unknown.

## 5. Implementation tasks

### Task 1 — Contract and acquisition integration

**Dependency:** separate implementation authorization. **Objective:** supply the writer with faithful, transport-independent observations.

Deliver the versioned codec contract, identifiers, typed errors, synthetic fixtures, request and producer context, ordered exchange history, selection and missing reasons. Keep original values before rendering. Accept when three observed exchanges survive, a blocked destination has no invented response, failed and partial precedence holds, configured and sent headers remain distinct, and disabled saving preserves public output without duplicating bodies. Validate with synthetic cases and focused redirect regressions (E01–E12, E28–E30, E33 as applicable).

### Task 2 — Secure writer and publication

**Dependency:** Task 1. **Objective:** persist independent private records within limits.

Deliver safe filesystem helpers, binary writer, manifest and digests, invocation accounting, publication protocol and unfinished-record detection. Accept when bytes and metadata round-trip exactly, absence and emptiness differ, collisions and unsafe objects cannot overwrite evidence, and interruptions never expose incomplete writes as committed. Validate temporary directories, boundaries, forced collisions, concurrent processes and deterministic write failures (E01–E08, E17–E23, E28–E30, E32).

### Task 3 — Offline reading and integrity

**Dependencies:** Tasks 1–2. **Objective:** provide safe independent reuse.

Deliver lookup, enumeration, exchange access, verified consumption, typed verification results and versioned valid and corrupt fixtures. Accept when records survive a fresh process and relocation, invalid data fails safely, enumeration avoids bodies, and consumers receive only verified bytes even under source substitution. Validate corruption, path attacks, resource bounds, offline operation and unavailable transport (E12–E19, E22, E31–E35).

### Task 4 — CLI and batch integration

**Dependencies:** Tasks 1–3. **Objective:** expose the approved operations through existing Unix workflows.

Deliver storage preflight and warnings, options, receipts, single and batch integration, scheduling stop and drain, compact listings, show and verify, formats, help and exit aggregation. Accept when existing fetch behavior remains compatible, duplicates stay independent, JSONL flushes promptly, active transfers survive budget stops, cancellation preserves published evidence and reports never disclose raw metadata. Validate synthetic CLI calls, process pipes, controlled scheduling and selected loopback integration (E09–E12, E21, E24–E35).

### Task 5 — Integrated validation and review preparation

**Dependencies:** Tasks 1–4. **Objective:** establish a reviewable module checkpoint.

Execute the matrix and relevant existing regressions. Correct authorized defects, inspect contracts, filesystem guarantees and cumulative diff. Update English usage, architecture, decisions as applicable, roadmap status and progress with exact commands, results, HEAD, limitations, pending checks and next action. Deliver evidence for each completion criterion. Unmet required checks remain blocked. When complete, record `awaiting_review`, request independent audit and stop. Never self-approve or prepare a later module.

## 6. Validation matrix

These are required behaviors, combinable in shared fixtures and subtests. Supplement automated checks with representative CLI workflows and exploratory cases targeting the highest-risk guarantees. Use existing unittest infrastructure. Reuse synthetic injection in `tests/test_fetch.py`, deterministic scheduling in `tests/test_batch.py`, offline CLI and temporary directories from `tests/test_cli.py`, and selected servers in `tests/test_transport.py`. No new external requests or repeated feasibility investigation.

| ID | Scenario and observable result |
| --- | --- |
| E01 | Binary including NUL, invalid UTF-8 and controls returns identical bytes. |
| E02 | UTF-8, CRLF and unusual line endings remain unchanged. |
| E03 | Empty, absent, HEAD and zero-retained cutoff cases remain distinct. |
| E04 | Duplicate headers, interim blocks and trailers preserve order and original values. |
| E05 | Gzip saves decoded bytes with independent encoded and decoded counts. |
| E06 | Body limit preserves exact prefix, incomplete state and prefix digest. |
| E07 | Premature close and timeout preserve available data and reason. |
| E08 | Header-only interruption invents no body. |
| E09 | Followed chain retains all exchanges and selected response. |
| E10 | Blocked, declined and exhausted redirects preserve earlier observations and decisions. |
| E11 | DNS, TLS, policy and transport failures remain valid records with missing reasons. |
| E12 | Changed local settings after saving cannot alter historical provenance. |
| E13 | One-byte change fails verification. Replace or mutate the source between checking and delivery for both reader and CLI. Only the verified bytes or a safe failure may reach the consumer. Test buffer and snapshot paths, including snapshot exhaustion and cleanup. |
| E14 | Modified manifest or digest fails verification. |
| E15 | Missing, extra, substituted or size-inconsistent artifact is reported. |
| E16 | Reject malformed, duplicate-key, excessive, non-finite, inconsistent and unsupported manifests, including crafted data with recomputed digests. |
| E17 | Traversal, absolute references and invalid IDs cannot access outside files. |
| E18 | Reject symlinked roots, records, artifacts and unsafe ownership or modes. Check private creation. |
| E19 | Reject FIFOs, devices, directories and unexpected hard links without blocking. |
| E20 | Forced ID collision leaves previous evidence unchanged. |
| E21 | Inject permission, disk-full, short write, flush and sync failures. No false success. Preflight failure starts no acquisition. |
| E22 | Interrupt staging, artifact, manifest, digest, publication and parent sync stages. Check visibility, durability reporting and recovery in a fresh process, including abrupt subprocess termination. |
| E23 | Independent concurrent invocations sharing a root publish distinct complete records. |
| E24 | Duplicate targets finishing out of order retain correct input, run and completion identity. |
| E25 | Mixed acquisition and storage outcomes preserve receipts, streams and exit precedence, including malformed late input. |
| E26 | Ctrl+C preserves committed and available partial results, stops scheduling and closes JSON. |
| E27 | JSONL flushes a result after its save decision while stdin remains open. |
| E28 | Seed synthetic secrets in URLs, redirects, headers and custom values. Check exact disk metadata and redacted reports, prompts and diagnostics. |
| E29 | Saving alone preserves every available metadata field. Check one privacy warning on stderr, independent of request notice settings. No warning offline or without saving. |
| E30 | Secret-bearing bodies persist regardless of display flags. Disclose only explicitly after verified consumption. |
| E31 | With PycURL unavailable and network disabled, all offline commands work without DNS, sockets or transport initialization. |
| E32 | Test manifest and invocation limits below, at and above boundaries, defaults and overrides. Use synchronized workers, prefetched input and stalled stdin. Prove no new starts after exhaustion, active drain, later smaller fits, preserved records, explicit stop and unsaved reasons, accurate exit and no phantom results. |
| E33 | Existing fetch, version and config contracts remain compatible without storage options. |
| E34 | Move an independent record to another trusted root and verify it successfully. |
| E35 | Hostile controls stay escaped. Check compact blocks with all six listing fields, run filtering, hop selection, valid JSON/JSONL and clean pipes. |

Use deterministic injected errors instead of filling a disk. Use synthetic results for most tests. Run native checks only inside a fresh loopback-only namespace with a compatible existing environment. Validation commands from the repository root use an existing Python and compatible native transport environment.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_evidence*.py' -v
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
unshare -Urn sh -ec 'ip link set lo up; export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1; python3 -W always::ResourceWarning -m unittest discover -s tests -v'
```

Document actual environment, selected cases, skips and failures. An unexecuted native check cannot count as a pass.

## 7. Module completion checklist

Require observable evidence against every item in the final review.

- [x] **Fidelity.** Versioned records cover complete, partial and failed results. All observed exchanges and redirect links, exact retained bytes, empty versus absent bodies, unredacted ordered metadata, settings, provenance, timings, TLS, counts and missing reasons survive round trips. Document parsed-header and decoded-body limits.
- [x] **Persistence.** Only explicit saving writes evidence. Unique IDs, invocation grouping, duplicates, relocation and fresh-process retrieval work. A small offline reader provides validated metadata and exact verified artifacts without PycURL or network activity.
- [x] **Integrity.** Check every manifest digest, artifact digest and size. Detect missing, substituted, changed and inconsistent files. Neither offline display nor reader can deliver different bytes from those verified. Document authenticity limitations.
- [x] **Filesystem.** Enforce private modes, ownership, controlled paths, safe file types, no symlink traversal, exclusive publication and no overwrite. Identify unfinished work and preserve existing records through interruption.
- [x] **Privacy.** Full metadata and bodies stay private on disk. Warn once on save. Keep ordinary reports redacted, diagnostics safe, bodies explicit, terminal output escaped and machine streams clean. No active warnings offline.
- [x] **Operations.** Compact listings, show, verify, receipts, all formats and exit semantics pass. Preserve bounded concurrency, completion order, streaming before EOF, duplicate identity, cancellation and separate acquisition and storage outcomes.
- [x] **Limits.** Enforce both budgets. Stop new scheduling on exhaustion, drain active work, save only fitting records and report omissions and stopping reasons accurately. Bound memory and temporary resources when enumerating, hashing and delivering bytes.
- [x] **Compatibility.** Existing behavior without saving, transport security and acquisition limits remain intact. No new dependencies or unrelated changes.
- [x] **Validation.** Contract fixtures, success, adversarial and fault tests, relevant regression checks and controlled native integration pass. Record exact commands, results, limitations and any unverified scope.
- [x] **Review.** Review cumulative diff and documentation. No unresolved critical or high findings. At `awaiting_review` request independent audit and stop. Findings require severity, location, reproduction, impact, recommendation and uncovered scope. Owner approval alone closes the module.

## 8. Delegation and escalation

After authorization, proceed autonomously through routine fixes and tests. Delegate exact filenames, dataclasses, helper boundaries, typed error details, queue payloads, temporary suffixes, hashing chunks, presentation spacing, fixture organization, safe publication choice and narrow integration refactors to the implementing agent. Keep the codec, filesystem writer, reader and presentation responsibilities clear. No generic backend framework is needed.

Escalate to the owner if any of the following is necessary or unresolved. Document the blocker and alternatives, stop affected work and continue independent authorized work where possible.

1. An approved security or verified-consumption guarantee cannot be met.
2. Preservation requires changing approved acquisition invariants, requests, limits, security or redirect behavior beyond D-018.
3. A new dependency or backend such as SQLite becomes necessary.
4. An incompatible public contract or unapproved exit-code change is needed.
5. A material privacy decision falls outside the approved preservation policy.
6. A critical or high finding requires changes beyond this module.
7. Required validation is unavailable with no equivalent safe alternative.
8. Completion needs unauthorized actions such as installing dependencies, external tests, publication, protected-branch changes or work in another module.

Defer inventory, HTML/JS/CSS extraction, secondary retrieval, analysis and inference, detection, browser interaction, indexes, search, deduplication, compression, encryption, signatures, external timestamps, formal custody, automatic deletion, recovery or migration, archives, synchronization, calibration, additional platform certification, packaging and distribution.

## 9. Implementation choices and review record

- The codec in `evidence.py` produces an independent version "1" manifest. Input, completion and hop indexes start at zero. The writer hashes the same immutable acquisition bytes it writes in fixed chunks. Manifest sizing includes the 65-byte digest file.
- The filesystem layer walks paths through no-follow directory descriptors. Linux `O_PATH` lets it inspect the inode before opening it for data. It reads regular single-link files through the checked inode in `/proc/self/fd`. Root creation requires an existing trusted parent. Private object modes are validated, including objects created under the caller's umask.
- The writer preflights Linux `renameat2(RENAME_NOREPLACE)` and directory synchronization on the chosen filesystem. It syncs staged files and directories, publishes by exclusive rename and syncs the root before acknowledging. Failure of the last sync can leave a visible record with unconfirmed durability. Abrupt termination can leave private staging data.
- The reader verifies bodies up to 64 KiB in memory. Larger bodies use an anonymous temporary snapshot streamed in 64 KiB chunks. Snapshot writes are bounded by the artifact size and the independent reader ceiling. A zero ceiling permits in-memory reads up to 64 KiB and rejects artifacts that require a temporary snapshot. The consumer receives a read-only interface to the verified copy with reads limited to 64 KiB per call. Full verification reads incrementally without a snapshot.
- Batch scheduling keeps intake stop and transfer cancellation separate. Completion order drives writes, receipts and output. A budget stop with unknown input completion reports a partial batch if some work succeeded. A late input error already detected retains exit 2.
- The final review verdict, owner approval, and validation results are recorded in the [closure entry](PROGRESS.md#2026-12-12--d-018-approved-and-completed).
