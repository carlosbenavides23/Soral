# Soral — Persistent progress

**Last updated:** 2026-12-12
**Offline foundation:** `approved` at `af26914` by the project owner.
**Latest approved work module:** Information and Evidence Storage at validated checkpoint `df2c013`.
**Documentation baseline before foundation corrections:** `bed0604` on `main`.

## Current status

| Work module | Status |
| --- | --- |
| HTTP Acquisition | `approved` |
| Information and Evidence Storage | `approved` |
| Analysis | `pending` |
| Experimentation and Calibration | `pending` |
| User Experience | `pending` |
| Distribution | `pending` |

The initial HTTP Acquisition design is agreed in D-013 and D-014, alongside the module roadmap in D-012. D-014 records the remaining implementation questions. The owner approved PycURL/libcurl in D-016. The owner approved D-017, Tasks 1 through 3 at `e3ca380`, `d201f1f`, and `64fb159`, the output refinements at `ce6d3ee`, and Task 4 including the final batch presentation at `0138e4f`. HTTP Acquisition is completed and approved.

## Next steps

D-018 is complete. Analysis remains pending and requires separate owner authorization.

## Mandatory template for new entries

```markdown
### YYYY-MM-DD — [Work module] [Summary]
**Session / owner:**
**User authorization:**
**Previous -> new status:**
**HEAD before / after:**
**Modified files:**
**Specific changes:**
**Tests run (command + result):**
**Tests NOT run / reason:**
**Security findings and residual risks:**
**New decisions / link to DECISIONS.md:**
**What we learned / how to verify it:**
**Next permitted action:**
```

## Integrity rule

This document is **not sufficient proof** that a feature exists. The continuing session must check each claim against code, tests, Git history, and available artifacts. Do not mark `approved` without explicit user instruction.

## Session log

### 2026-12-12 — D-018 approved and completed

The final independent review of `df2c013` against `5cf5d7d` returned **APPROVED FOR OWNER ACCEPTANCE**. The project owner then explicitly approved D-018, including all five tasks, and authorized its integration into `main`. All blocking findings were resolved, including the final TLS consistency correction under D18-R02-A.1. D-018 moved from `awaiting_review` to `approved` and is complete.

The final integrated suite passed **84 tests**, including **23 native tests**. The owner passed **10 manual scenarios** and verified seven original records and seven body artifacts. The independent reviewer verified **25 historical evidence records and 23 artifacts** offline. The reviewer also reproduced cancellation after trusted TLS establishment and before outgoing HTTP headers, then confirmed successful evidence publication and offline verification.

The four presentation observations in the [owner manual validation entry](#2026-12-12--owner-manual-validation-of-d-018) remain deferred to User Experience. Recorded transport limitations still apply, including the [libcurl EOF behavior](#2026-12-12--d-018-corrections-after-independent-re-review), unavailable TLS protocol and cipher metadata, and fingerprints that depend on the native backend.

This closure updates AGENTS.md, README.md, and the architecture, decisions, evidence plan, roadmap, and progress documents. Existing validation results apply to the approved implementation checkpoint. No tests were rerun for the documentation-only closure. Analysis remains pending.

### 2026-12-12 — D18-R02-A.1 TLS progress correction

The owner approved the TLS decision table and authorized this correction at `5cf5d7d` on `feature/evidence-storage`. This entry accompanies the corrective commit. D-018 remains `awaiting_review`.

`src/soral/evidence.py` now validates TLS progress separately from terminal HTTP observations. DNS failure and explicit TLS negotiation errors exclude completed TLS observations on the affected exchange. An ambiguous pre-request error can retain completed TLS when the same exchange records a positive TLS completion time and the verification state agrees with request settings. A certificate fingerprint can survive a failed or interrupted negotiation. Earlier exchanges and HTTPS interruptions after HTTP activity preserve their observations. Plain HTTP has no TLS metadata or TLS completion time. Acquisition, the v1 manifest layout, and CLI output contracts use their existing behavior.

`tests/test_evidence_native.py` adds a trusted loopback HTTPS regression that sets the cancellation event at libcurl's pre-request callback and delegates to the production callback. The transport recorded `cancelled / connect`, `verified`, positive `tls_ms`, and no outgoing HTTP headers. The writer published the genuine acquisition. The offline CLI verified the record with zero body artifacts. The same fixture exercised a trusted successful transfer, a trusted transfer cut short after the request, and an earlier verified HTTPS hop followed by failure on a later HTTP hop. Other native fixtures exercised TCP refusal, a handshake timeout and certificate verification failure.

```sh
unshare -Urn sh -ec 'ip link set lo up && export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src:tests PYTHONDONTWRITEBYTECODE=1 && .venv/bin/python -B -m unittest -v test_evidence_native.NativeEvidenceTests.test_native_trusted_tls_before_request_and_after_request test_evidence_native.NativeEvidenceTests.test_terminal_error_and_tls_consistency'
unshare -Urn sh -ec 'ip link set lo up && export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 && .venv/bin/python -B -W always::ResourceWarning -m unittest discover -s tests -v'
PYTHONPATH=src .venv/bin/python -B -S -m soral evidence verify /tmp/d018-rereview.t3kHiNYG/records --format json
PYTHONPATH=src .venv/bin/python -B -S -m soral evidence verify /tmp/d018-rereview.t3kHiNYG/tls --format json
PYTHONPATH=src .venv/bin/python -B -S -m soral evidence verify /tmp/soral-d018-final.Bhfoafvf/tmps6vtet0c/records --format json
git diff --check
```

The two focused tests passed during development. The final integrated run passed all **84 tests**, including **23 native tests**, in a loopback-only namespace. The matching-digest decision-table cases rejected impossible DNS, handshake and verification combinations and accepted coherent pre-request completion, failed handshakes with fingerprints, and successful or interrupted transfers with unavailable optional metadata.

An offline Python probe invoked the verification commands above and verified **25 genuine historical records and 23 artifacts** with site packages disabled. The probe also ran `evidence show` and `evidence verify` against rehashed temporary copies of a historical TLS record. A fingerprint on a failed certificate verification passed. A pre-request failure claiming verified TLS passed with a positive `tls_ms` and failed with `invalid_manifest` after that observation was removed. Exact connection progress can be unavailable. Protocol and cipher remain unsupported by the current producer, and peer fingerprint availability depends on the native backend. Wider native-build coverage remains unverified. The libcurl EOF limitation and deferred UX observations below still apply. Final independent review is pending.

### 2026-12-12 — D-018 TLS and header budget follow-up

The owner authorized D18-R02-A.1 and D18-R02-B.1 at `d441298` on `feature/evidence-storage`. This entry accompanies the corrected checkpoint. D-018 remains `awaiting_review`.

- `src/soral/evidence.py` rejects observations of successful TLS establishment on the exchange affected by a destination, connection or handshake failure. Certificate fingerprints remain admissible during a failed handshake. Earlier TLS exchanges and interruptions after TLS establishment retain their observations.
- The validator checks the minimum header size implied by retained status lines and fields even when both counters are unavailable. It charges at least that minimum against the cumulative header budget and uses known counts when available. The lower bound does not assume the terminating blank line was received.
- `tests/test_evidence_native.py` covers rehashed contradictions for the three failure phases, a TLS completion timing on a failed handshake, and zero and cumulative header budget boundaries with missing counters. Native CLI cases also preserved TLS on an earlier redirect and on a transfer interrupted after TLS establishment.

```sh
unshare -Urn sh -ec 'ip link set lo up && export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 && .venv/bin/python -B -W always::ResourceWarning -m unittest discover -s tests -v'
PYTHONPATH=src .venv/bin/python -B -S /tmp/soral-d018-a1b1-check.py
git diff --check
```

The loopback-only integrated suite passed all 83 tests, including 22 native tests. The offline CLI probe verified 23 genuine historical HTTP records and two TLS records with site packages disabled. The HTTP records include the documented libcurl EOF case. A rehashed two-hop copy with a known count on the first hop and unavailable counters on the second passed at the combined lower bound and failed one byte below it. Parsed fields establish a conservative minimum when exact counts are unavailable. They cannot establish the original wire size or reconstruct framing. The owner validation and deferred UX observations below still apply. Final independent review is pending.

### 2026-12-12 — Owner manual validation of D-018

The project owner reports that all ten manual scenarios passed. They covered individual acquisition and saving; filesystem layout and permissions; listing and structured output; retrieval and body recovery; redirects and hop selection; batches, duplicate targets and run grouping; failed acquisition storage and verification; budget exhaustion and scheduling stop; portability, tampering and modified body rejection; and protection of existing records. Final verification confirmed seven valid original evidence records and seven verified body artifacts.

Four non-blocking presentation observations are deferred to the User Experience module. `evidence show --verbose` embeds JSON in text output instead of organized human-readable sections consistent with `fetch --verbose`. That output also repeats information between `response` and `exchanges`. Review presentation without prematurely changing structured output contracts. `producer.tls_backend` is unnecessarily redacted. The active acquisition warning sometimes appears after the first batch result. Investigate stdout/stderr ordering during UX work. The underlying cause has not been confirmed.

D-018 remains `awaiting_review`. Final independent review and explicit owner approval are pending. No code changes or automated tests were part of this manual validation documentation update.

### 2026-12-12 — D-018 corrections after independent re-review

The owner authorized D18-R02-A, D18-R02-B and D18-R09 from the re-review of `502f004` on `feature/evidence-storage`. The module remains `awaiting_review`. The commit containing this entry is the corrected checkpoint.

- **D18-R02-A.** `src/soral/evidence.py` checks terminal error codes and phases against the relevant exchange or the failed attempt following a redirect. It also relates TLS verification state to HTTPS, request settings and the terminal error. Native tests saved successful and rejected TLS redirects. Offline verification rejected rehashed copies that claimed a blocked destination after its completed response, failed TLS verification under `--insecure`, or a conflicting failure phase, hop or TLS state.
- **D18-R02-B.** The same validator checks header block order and header count lower bounds, integer redirect statuses and cumulative transfer accounting. Native records preserved decoded and retained counts during real body and header cutoff, including a zero-byte prefix on the second hop. Rehashed copies with inconsistent counts, misplaced or extra status blocks, and floating-point redirect statuses were rejected. The writer runs this validator before publication. `tests/test_evidence_native.py` and `tests/test_evidence_store.py` cover native records and synthetic contract cases.
- **D18-R09.** `src/soral/evidence_cli.py` records when `show` has emitted its structured result. An injected snapshot close failure returned exit 1, preserved one parseable JSON or JSONL record with the exact verified body, and reported a safe error on stderr. Initial and mid-delivery read failure regressions also passed. The fault regression is in `tests/test_evidence_cli.py`.

#### Execution record

Python 3.15.2, PycURL 7.49.1, libcurl 8.24.0 and OpenSSL 3.5.10 on Linux. All active fixtures ran in fresh loopback-only namespaces. Tests and CLI probes used temporary roots.

```sh
unshare -Urn sh -ec 'ip link set lo up && export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 && .venv/bin/python -B -W always::ResourceWarning -m unittest discover -s tests -v'
unshare -Urn sh -ec 'ip link set lo up && export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src && .venv/bin/python -B "$1"' sh /tmp/soral-d018-final.Bhfoafvf/probe.py
PYTHONPATH=src .venv/bin/python -B -S -m soral evidence verify /tmp/d018-rereview.t3kHiNYG/records --format json
git diff --check
```

The integrated suite passed all **83 tests**, including **22 native**. The CLI probe saved and verified **8 records and 7 artifacts**. It exercised an OPTIONS redirect with interim headers and trailers, a header limit reached at the trailer delimiter, a malformed trailer with a retained body prefix, a lone 103, and 103 followed by rejected 099 and 101 status lines. It verified a 96,000-byte binary body with an exact snapshot ceiling and refused a ceiling one byte lower without disclosing the body. Rehashed copies accepted a compatible optional null with an escaped pointer and rejected a misplaced trailer and a false historical outcome. Offline verification with site packages disabled accepted all 15 genuine HTTP records preserved from the review of `502f004`.

The probe also observed that this libcurl build can report a response complete after EOF follows a final status and field without a blank-line terminator. Evidence preserves the transport's completion and parsed observations. The codec has no raw header delimiters from which to reconstruct wire validity. A recomputed digest can accompany a contradictory record, which is why the tests confirm semantic rejection through the normal reader. These checks do not establish provenance or authenticity. Wider native-build coverage, physical power loss, artifacts larger than 1 GiB and real snapshot close faults were outside this validation.

The targeted checks support fidelity, semantic integrity and structured-output framing for the reported findings. The integrated suite also exercised applicable persistence, filesystem, privacy, limits and acquisition compatibility regressions. Independent review of the corrected checkpoint is the next step. Final approval remains with the project owner.

### 2026-12-12 — D-018 corrective checkpoint for independent re-review

The owner authorized all eight independent review findings from `b477cdd` on `feature/evidence-storage`, including the narrow transport error-classification correction to the approved HTTP Acquisition module. Milestones `3143a7f` and `b55a84a` contain the executable changes and regressions. The module remains `awaiting_review`. The owner retains the approval decision.

| Finding | Correction and observed result |
| --- | --- |
| D18-R01 | Resolve the supported PycURL reply error alias and classify unsupported HTTP response codes after request transmission. Native refusal produced structured single and redirected results, preserved the earlier 302 and let a batch save all three acquisitions. The same batch continued without saving. |
| D18-R02 | Validate v1 semantics before publication and on read. Check exchange status and method, completion, representation and accounting, redirect links and outcomes, TLS verification and missing pointers. The exercised contradictions were rejected with recomputed digests. Independent re-review found additional contradictions, addressed in the entry above. Compatible optional nested nulls stayed inert. |
| D18-R03 | Protect record directories and their descendants during the anchored writer path walk. A nested CLI save failed before any HTTP request, created no directory and left original file digests and verification intact. |
| D18-R04 | Enforce an independent 1 GiB snapshot limit before allocation and throughout copying, with `evidence show --max-read-bytes` as the override. Exact-fit display worked, one byte under the required size failed without a body, and `verify` stayed incremental. |
| D18-R05 | Close producer input under the same lock used to accept input errors. An error recorded before budget exhaustion retained exit 2. A malformed line supplied after the stop left exit 3, allowed the active save and started no later target. |
| D18-R06 | Use the explicitly selected hop for the top-level status and size in text, JSON and JSONL. The acquisition fields retain the historical outcome and selected index. |
| D18-R07 | On a mid-output snapshot read error, close the same JSON or JSONL object with a typed error and explicit delivery status. Injected failures before and after the first chunk each produced one parseable object and exit 1. A streamed prefix contains only previously verified bytes and is marked incomplete. |
| D18-R08 | Correct the previous suite's native count to 18 out of 71. Record automated, functional and exploratory validation in AGENTS, architecture and roadmap as complementary practices scaled to change risk. |

The functional exercise found that libcurl exposes a malformed `099` status line as an observed block before rejecting the response. A direct loopback PycURL check reported error 1 for `000` and `099`, and error 52 for a lone interim `100`. The final implementation preserves the rejected numeric block and leaves the final response status absent. Native regression checks cover `000` and `099`. A first fixture run also resolved `localhost` to IPv6 while the fixture listened on IPv4. Using the listener's literal address isolated the application behavior.

#### Execution record

Fedora 45, Python 3.15.2, PycURL 7.49.1, libcurl 8.24.0 and OpenSSL 3.5.10. Native tests and the functional exercise ran in fresh network namespaces containing only loopback. The functional scripts used transient fixtures outside the repository.

```sh
unshare -Urn sh -ec 'ip link set lo up && export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 && .venv/bin/python -W always::ResourceWarning -m unittest discover -s tests -v'
PYTHONPATH=src:tests PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m unittest test_evidence_cli.EvidenceCLITests.test_malformed_detected_input_takes_precedence_after_budget_stop test_evidence_cli.EvidenceCLITests.test_late_input_error_does_not_override_budget_stop -v
unshare -Urn sh -ec 'ip link set lo up && PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B "$1"' sh /tmp/soral-d018-validation.idJ9ZL/validate.py
PYTHONPATH=src:tests PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B /tmp/soral-d018-validation.idJ9ZL/sparse.py
unshare -Urn sh -ec 'ip link set lo up && .venv/bin/python -B "$1"' sh /tmp/soral-d018-validation.idJ9ZL/native-status.py
git diff --check b477cdd
```

Integrated suite **80 passed**, including 20 native tests. The two input-precedence cases passed again after making their test ordering explicit. The normal CLI accepted a three-hop chain with statuses 302, 302 and 200. The requested first hop showed 302 and six bytes while the manifest retained selected index 2. Disk inspection confirmed ordered duplicate headers, full fixture cookie and configured header, exact binary bytes, and modes 0700 and 0600. Ordinary reports omitted the fixture secrets. The 67,503-byte body was accepted with an exact ceiling and refused at 67,502 bytes. All three artifacts verified. Relocation preserved verification, and changing the relocated record's final status to 403 while keeping a matching manifest digest failed semantic validation.

Exploratory CLI runs checked malformed wire status and invalid Location handling with and without following, a nested save below a record's bodies directory, a real stdin batch continuing after refusal, and a budget stop while stdin was still open. The stopped batch flushed its first JSONL receipt, reported the smaller active save, ignored a later malformed line and exited 3 with the pending target untouched. An 8 MiB sparse artifact with zero allocated source data and a declared 2 GiB acquisition limit was refused by `show` under a 64 KiB reader ceiling. Incremental `verify` checked its full logical digest and exited 0. Deterministic snapshot read faults verified structured delivery framing without filling a disk.

#### D-018 completion criteria at the corrective checkpoint

| Criterion | Evidence and limits |
| --- | --- |
| Fidelity | Native and CLI execution covered complete, partial and failed results, followed and rejected redirects, decoded and exact body bytes, prefixes, ordered duplicate fields, interim and trailer blocks, configured versus observed data and the extra rejected-status case. Native TLS and provenance also ran in the integrated suite. Raw header bytes and encoded bodies remain outside the acquisition contract. |
| Persistence | Executed access by ID in a fresh process, relocation, distinct duplicate records, independent concurrent publication and opt-in saving. Offline tests exercised the reader while disabling PycURL and trapping socket and resolver calls. |
| Integrity | Executed manifest and body hash and size mismatches, missing and substituted paths, recomputed contradictory metadata, writer rejection before publication and source changes after verification. Source inspection confirms the reader consumes the copied buffer or retained temporary handle in chunks of at most 64 KiB. Digests provide integrity checks within the approved trust model. |
| Filesystem | Executed private modes, rejected ownership and unsafe object fixtures, collision and interrupted-write tests, and preflight rejection inside a real published record. Descriptor-relative no-follow access and exclusive publication were inspected. Physical power loss, other filesystems and same-account adversarial mutation remain outside demonstrated coverage. |
| Privacy | Observed the independent save warning, private original values on disk, safe listings, redacted output and explicit verified body display. Existing limits of URL and header redaction still apply. |
| Operations | Executed text, JSON and JSONL, consistent hop selection, structured failed acquisitions and receipts, completion ordering, Ctrl+C, output before stdin EOF, exit precedence and injected snapshot read failures. A consumer can distinguish an explicitly reported partial delivery from a complete body. A closed stdout or process termination can interrupt a stream. |
| Limits | Executed invocation and manifest limits, exact snapshot fits and over-limit rejection, early allocation checks, sparse accounting, small active saves after a budget stop and snapshot cleanup. Independent incremental verification for larger-than-configured artifacts was exercised at small scale. Physical workloads above the 1 GiB default were outside the test size. |
| Compatibility | Integrated loopback tests covered approved acquisition behavior, including TLS policy, destination checks and saving disabled. Comparison with `b477cdd` confirmed the production transport change is limited to error classification. Python 3.15.2 on Fedora was exercised. Broader platform and runtime certification remain outside this checkpoint. |
| Validation | Automated regressions, actual CLI functional workflows and targeted exploratory checks passed. This record distinguishes execution, inspection and unverified scope. |
| Review | Reviewed the corrective diff, including the earlier independent findings. Independent re-review of this checkpoint is pending. |

No unresolved defect was observed in the executed corrective scenarios. The snapshot cap bounds local temporary writes even when a sparse artifact's manifest claims a much larger acquisition allowance. The next permitted step is independent re-review.

### 2026-12-12 — D-018 delivered for independent review

The owner explicitly authorized the entire Information and Evidence Storage module in one goal. All five tasks were delivered. The module advanced from `pending` through implementation and testing to `awaiting_review`. The work started at `d0ce6e9` on `feature/evidence-storage`. Local milestones were `a3862e4` for acquisition capture, codec, store and reader, and `04b2472` for CLI, batch scheduling and integration tests. This review commit adds the final verified-reader read bound and documentation.

Affected paths include acquisition contracts, orchestration, transport provenance, scheduler and CLI under `src/soral/`, the `evidence*.py` modules, `tests/test_evidence_*.py` and `tests/fixtures/http-evidence-v1-*.json`. Usage, architecture and status are recorded in README, AGENTS, the implementation plan, decisions, roadmap and this log.

#### Executed validation

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -p 'test_evidence*.py' -q
unshare -Urn sh -ec 'ip link set lo up && export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 && .venv/bin/python -W always::ResourceWarning -m unittest discover -s tests -v'
unshare -Urn sh -ec 'ip link set lo up && export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 && .venv/bin/python -W always::ResourceWarning -m unittest discover -s tests -p "test_evidence_native.py" -v'
git diff --cached --check
git diff --check d0ce6e9
```

Full suite **71 passed**, including 18 native tests with only loopback. After the final per-read bound, **20 offline evidence tests passed**, with native fixtures skipped in that run, and a separate isolated run passed **all five native evidence tests**. Fedora 45, Python 3.15.2, PycURL 7.49.1, libcurl 8.24.0 and OpenSSL 3.5.10. All network traffic in validation stayed on local fixtures. Git whitespace checks passed. The cumulative diff was reviewed against the baseline.

#### Completion criteria

| Criterion | Implementation review evidence |
| --- | --- |
| Fidelity | E01–E12 cover binary and decoded data, empty and missing bodies, complete, partial and failed results, retained prefixes, duplicate and trailer fields, redirect lineage, preserved settings, timing, TLS and runtime provenance. |
| Persistence | E23–E24, E28–E31 and E34 cover opt-in saving, independent IDs and run grouping, disk privacy, relocation, fresh-process reads and offline use without PycURL. |
| Integrity | E13–E16 verify hashes, sizes and strict schema behavior. Source mutation after verification cannot change the bytes delivered by the internal reader or CLI. |
| Filesystem | E17–E23 cover controlled paths, unsafe roots and objects, private modes, collisions, concurrent writers, interrupted stages, injected writes and uncertain post-publication sync. |
| Privacy | E28–E31 and E35 cover unredacted storage, independent warnings, explicit body display and redacted, control-safe output. |
| Operations | E24–E27 and E35 cover compact listings, all formats, receipts, historical statuses, completion order, stdout and stderr, flushing, Ctrl+C and exit precedence. |
| Limits | E21, E27 and E32 cover storage faults, manifest and budget boundaries, stalled input, stop and drain, preservation of committed records and smaller active saves after a larger result fails. |
| Compatibility | E31 and E33 plus all pre-existing tests cover offline isolation and the approved non-saving acquisition contracts and transport protections. |
| Validation | Stable version-1 fixtures, synthetic corruption and fault injection, loopback CLI integration and the previous HTTP suite passed as recorded above. |
| Review | Cumulative implementation review found no unresolved critical or high-severity findings. The module is ready for independent audit and final owner approval. |

A test exposed a context manager mapping malformed streaming input to a filesystem error. Restricting storage error handling to filesystem setup restored exit 2 after started work reported. The regression remains in the suite.

Delegated decisions include Linux exclusive rename, descriptor-based file inspection, private snapshots for large artifacts, and 64 KiB bounded reads. The approved plan and output contracts were preserved. Local filesystem power-loss behavior, other platforms and production transport builds outside the tested environment were outside verification. Disk-full and unsafe file behavior used injected failures and local fixtures. A successfully verified record establishes consistency with its digests. It does not establish who acquired it.

To check the consumption guarantee, E13 replaces the original after verification and checks the data delivered to the consumer. This catches reopening the original even when verification itself was correct. The next permitted action is independent audit. Analysis remains pending.

### 2026-12-12 — D-018 architecture approved, implementation pending

The owner approved the storage design, plan and acceptance criteria with amendments A–D and authorized a local documentation commit only. Information and Evidence Storage stays `pending`. Baseline HEAD `74c0738` on `main`. Documentation branch `feature/evidence-storage` created at that commit.

Added `docs/EVIDENCE-STORAGE.md` with the contract, five tasks, E01–E35, completion criteria and escalation rules. Recorded D-018 in `docs/DECISIONS.md` and aligned `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `README.md`, `AGENTS.md` and this progress log. After separate authorization, one goal can execute all five tasks without intermediate approvals. Independent review and final owner approval remain required.

Documentation checks passed with `git diff --cached --check`, `git diff --cached --stat` and local Python assertions for plan links, task and validation IDs and superseded options. No application tests or network checks were needed. All implementation and runtime validation remain pending. Saved data will be sensitive. E13 checks why verifying a path before reopening it is insufficient by changing the source before consumption. E32 checks that stopping new work leaves active transfers able to finish.

Next permitted step is separate owner authorization for implementation. No implementation goal was started.

### HTTP Acquisition module closed

The owner approved Task 4 and its final batch presentation at baseline `0138e4f`. The owner reported satisfactory manual validation of batch acquisition, stdin, JSONL interoperability, mixed outcomes, destination blocking, and batch presentation. Task 4 moved from `awaiting_review` to `approved`. HTTP Acquisition moved from `in_progress` to completed and `approved`.

`soral fetch` supports individual and bounded concurrent acquisition from positional URLs, files and stdin. It checks each destination and redirect, preserves partial responses within configured limits, and provides text, JSON and streaming JSONL. Batch results preserve duplicates and completion order. Ctrl+C uses cooperative cancellation and retains results already available. Text output groups acquisition details and places the redacted original URL above each batch result.

The controlled validation covered HTTP/1.1 on Fedora. Windows acquisition fails closed, HTTP/2 and HTTP/3 are disabled, and minimum compatible builds and macOS support have not been established. TLS protocol and cipher observations are unavailable in the current adapter, and certificate fingerprints depend on the TLS backend. Redaction can miss arbitrary secrets in ordinary paths or allowed header values. Encoded byte counts may be unavailable for interrupted responses, and header accounting follows libcurl's parsed lines. A native resolver call can finish after the caller stops waiting. Cancellation of an idle transfer depends on libcurl's progress callback.

Evidence persistence remains with Information and Evidence Storage. Content analysis remains with Analysis, extended stability and resource measurements with Experimentation and Calibration, and platform and installation validation with Distribution. No later module has started. This closure updates `AGENTS.md`, README, architecture, decisions, roadmap and progress. Reviewed the documentation diff without repeating automated tests.

### Final batch text presentation

Starting from `40624a4`, added a redacted original URL heading to each batch text result and a horizontal separator between results in `src/soral/fetch_cli.py`. The heading reuses the existing URL redactor. Terminal colors enable a bold heading and dim separator, while redirected output and `NO_COLOR` use plain text. The existing outcome and sections follow the heading. Single-target and machine-readable output retain their existing formats.

`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p test_batch.py -v` passed 8 tests. The same command with `-p test_fetch.py` passed 11 tests. These checks covered all three outcomes, redaction, control-character escaping, duplicate targets, completion order, terminal styling and existing output formats. The tests used synthetic acquisitions. Task 4 remains `awaiting_review` and HTTP Acquisition remains `in_progress`. The next step is Task 4 review.

### HTTP Acquisition Task 4 delivered for review

The owner approved the output refinements at `ce6d3ee` and authorized Task 4. Task 4 is `awaiting_review`. HTTP Acquisition remains `in_progress`. Added `src/soral/batch.py` and `tests/test_batch.py`, extended the CLI, and threaded cooperative cancellation through the existing acquisition, resolver and transport. Updated current decisions, status and usage documentation.

A bounded thread pool reuses individual acquisition. It preserves duplicates, reads positionals and line-based input, emits completion order through a single writer, and preserves per-target policy and limits. Batch JSON uses an array. JSONL flushes before stdin reaches EOF. Tests confirmed one notice, no connections to forbidden destinations, no cross-target header or budget leakage, aggregate exit codes, and Ctrl+C exit 130 with a complete result and an active partial prefix preserved. Resolver calls may outlive the caller until the system resolver returns. Their outstanding number is bounded separately, and their late results cannot connect.

All 44 tests passed on the existing Fedora PycURL/libcurl environment, including the isolated production batch cases and the individual regressions. The feasibility experiments were outside this run:

```sh
unshare -Urn sh -ec 'ip link set lo up; export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1; /tmp/soral-check.LdhhoeoS/env/bin/python -W always::ResourceWarning -m unittest discover -s tests -v'
```

Batch cancellation is cooperative. libcurl's idle progress callback can delay teardown. Output already written remains available and a JSON array is closed on ordinary Ctrl+C. Streaming input errors can be discovered after earlier acquisitions begin. The next permitted action is Task 4 review.

### Acquisition output refinements

The owner approved Task 3 at `64fb159` and authorized targeted presentation changes. HTTP Acquisition remains `in_progress`. The shared redacted view now retains ordinary paths and standard header values while protecting authentication, cookies, query data, and unlisted header values. Recognized sensitive path components are masked. These rules cannot detect arbitrary secrets in paths or allowlisted values. The default text summary groups request, response, and transfer fields. Text displays timings to two decimal places, fingerprints line by line, and readable body line breaks with terminal controls escaped. Machine output preserves timing precision and Base64 bytes. Updated fetch help with defaults and units.

`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -p test_fetch.py -v` passed 11 tests. The targeted production redaction and pipes fixture also passed in the existing PycURL environment:

```sh
unshare -Urn sh -ec 'ip link set lo up; export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1; /tmp/soral-check.LdhhoeoS/env/bin/python -m unittest discover -s tests -p test_transport.py -k cli_redaction -v'
```

Files changed include `src/soral/acquisition_output.py`, `src/soral/fetch_cli.py`, both fetch and transport test files, and the current decisions, progress, roadmap and usage documentation. The targeted checks cover the output changes without repeating the Task 3 suite. Task 4 requires separate authorization.

### HTTP Acquisition Task 3 delivered for review

The owner approved Task 2 at `d201f1f` and authorized controlled validation. HTTP Acquisition remains `in_progress`. Task 3 is `awaiting_review`. The controlled tests exercise production acquisition. They use only a fresh Linux network namespace with a single loopback interface. The test for changed resolution assigns an address to that interface so the initial hop can pass the default public-address policy.

| Area | Observed result |
| --- | --- |
| Destination and reuse | A same-origin redirect with an unchanged IPv6 answer opened two TCP connections even though the first response offered keep-alive. Changing the answer to `::1` on the second hop produced exit 1, retained the earlier 302, and opened zero connections to the private endpoint. Forcing a wrong address into the native pin also yielded zero connections to either endpoint. |
| Proxies and redirects | HTTP and HTTPS used their intended peer and opened zero connections to the proxy decoys. Redirect tests covered follow, decline, a noninteractive pipe, the redirect limit, per-hop authorization, and stripping custom headers on an origin change. |
| Budgets and outcomes | Exact body and header boundaries succeeded. One byte below the header boundary retained the body and returned a partial result with exit 3. A timeout across two delayed hops retained the first 302 and identified the second hop. Complete 404s used exit 0 and interrupted 404s used exit 3. |
| Bytes and metadata | Compared complete gzip's encoded and decoded lengths with fixture bytes. Interrupted or limited bodies retained the exact prefix and reported the encoded count as unknown. A chunked fixture preserved interim, final and trailer blocks. A trusted HTTPS fixture verified the certificate fingerprint, timing order and sent-header parity with the server. |
| Output | Real CLI subprocesses kept secrets and terminal controls out of text, JSON and JSONL. The piped runs produced one machine record where requested, showed warnings on stderr and did not prompt. |

Two confirmed issues were corrected in `src/soral/destination.py` and `src/soral/http_transport.py`. Scoped IPv6 resolver entries now reject the whole answer set, including under `--allow-private`. The header budget now charges the ending CRLF of a completed nonempty trailer block when libcurl does not provide it to the callback. The regression tests are in `tests/test_transport.py`. Header counts remain application-level measurements because libcurl can normalize folded header lines.

Reused the isolated Fedora environment from feasibility. The command passed all 32 tests with CPython 3.15.2, PycURL 7.49.1, libcurl 8.24.0 and OpenSSL 3.5.10:

```sh
unshare -Urn sh -ec 'ip link set lo up; export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1; /tmp/soral-check.LdhhoeoS/env/bin/python -W always::ResourceWarning -m unittest discover -s tests -v'
```

The supported acquisition path exercised here uses HTTP/1.1 on Linux. HTTP/2 and HTTP/3 are disabled. Windows acquisition fails closed. TLS protocol and cipher remain unsupported in the adapter, and certificate fingerprint availability depends on the backend. Other builds and platforms were not validated. The next permitted action is Task 3 review.

### HTTP Acquisition Task 2 delivered for review

The owner approved Task 1 at `e3ca380` and authorized Task 2. The module remains `in_progress`. Task 2 is `awaiting_review`. Added destination authorization, a single-exchange PycURL adapter and redirect orchestration in `src/soral/destination.py`, `src/soral/http_transport.py` and `src/soral/fetch.py`. Wired the existing CLI and result contract to the adapter, added the PycURL dependency, and updated the task status and implementation notes.

Ran the focused suite using the existing PycURL environment and a fresh loopback-only namespace:

```sh
unshare -Urn sh -ec 'ip link set lo up; export SORAL_LOOPBACK_TESTS=1 PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1; /tmp/soral-check.LdhhoeoS/env/bin/python -W always::ResourceWarning -m unittest discover -s tests -v'
```

All 26 tests passed with CPython 3.15.2, PycURL 7.49.1, libcurl 8.24.0 and OpenSSL 3.5.10. Coverage includes destination rejection before TCP connections, IPv4 and IPv6 pinning, redirect outcomes and accumulated budgets, TLS failure and override, timeout phases, partial decoded bodies, and the `fetch` process entry point. The socket callback rejects unauthorized connection attempts, and the separate pre-request callback verifies the actual peer before sending HTTP. The existing foundation and synthetic CLI tests passed in the same run.

Task 3's broader validation, public network acquisitions, Windows acquisition, and HTTP/2 or HTTP/3 checks remain outside this run. The Windows transport fails closed. Encoded byte counts on incomplete transfers and backend-dependent TLS details can be unavailable. The next permitted action is Task 2 review.

### HTTP Acquisition Task 1 delivered for review

The module remains `in_progress`. Task 1 is implemented, tested and awaiting review. Its baseline is the approval commit `c4bf125`. Added `src/soral/acquisition.py`, `src/soral/acquisition_output.py`, `src/soral/fetch_cli.py` and `tests/test_fetch.py`. Updated `src/soral/cli.py`, README, architecture, roadmap and this record.

`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v` passed 17 tests on Linux with Python 3.15.2. Eight tests cover synthetic request settings and outcomes, duplicate headers, unavailable observations, binary fidelity, redaction, prompt eligibility, terminal color, and JSONL through pipes. Nine cover the offline foundation. The synthetic cases exercise the CLI with an injected result provider.

The normal command reports `transport_unavailable` and opens no connection. Use `soral fetch https://example.invalid/ --format jsonl` to inspect the structured result and stream separation. Header and URL redaction is conservative. Explicit body output can contain sensitive bytes. Destination validation, redirect execution, transfer accounting and transport-level tests belong to later tasks. No network experiments were needed. Next permitted action is review of Task 1.

### HTTP Acquisition Task 1 authorized

The owner approved D-017 and authorized only the individual URL contracts, CLI and presentation task. The module moved from `pending` to `in_progress`. Baseline HEAD was `fb9bc72`. This approval updates the agent instructions, architecture, decisions, roadmap and progress. The offline foundation remains `approved`. The approval change is documentary and requires no application tests.

### 2026-12-12 — HTTP transport approved and contract proposed

The owner approved PycURL/libcurl based on `e394880` and authorized documentation and planning only. The offline foundation remains `approved` and HTTP Acquisition remains `pending`.

Updated `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/ROADMAP.md` and this record. D-016 preserves the feasibility limits. D-017 proposes contracts and acceptance criteria for owner review. The earlier counter discrepancy motivates separate retained and transferred lengths.

Reviewed the documentation diff and links. Tests and feasibility experiments were outside this documentation task. The next action is owner review of D-017.

### 2026-12-12 — Follow-up feasibility checks

Owner-authorized preparation from `7ba9691`. The foundation remains `approved` and HTTP Acquisition remains `pending`. Updated this record and `docs/PYCURL-FEASIBILITY.md`, and added `experiments/loopback_limits.py`.

Ran `unshare -Urn sh -ec 'ip link set lo up; LC_ALL=C /tmp/soral-check.LdhhoeoS/env/bin/python experiments/loopback_limits.py'`. Destination, cutoff and timeout cases passed. The initial HTTPS header comparison exposed server-side line folding. The corrected metadata case and strengthened destination check passed in separate targeted runs. The assembled script was not rerun end to end. See the report for counts and coverage limits. D-004 remains provisional pending review. No production functionality changed.

### 2026-12-12 — Preparatory PycURL investigation

The owner authorized preparatory investigation only. Baseline HEAD was `7b066f5`. The foundation remains `approved` and HTTP Acquisition remains `pending`.

Added `experiments/loopback_isolation.py` and [PYCURL-FEASIBILITY.md](PYCURL-FEASIBILITY.md) and updated this record. The report includes reproduction commands and runtime versions. A fresh network namespace isolated native IP traffic. Local HTTP returned 204 on IPv4 and IPv6. HTTPS rejected the untrusted certificate and succeeded with explicit trust. Destination enforcement, transfer limits, partial results and redirect controls remain unverified. D-004 stays provisional. No foundation tests were repeated.

### 2026-12-12 — Offline foundation approved

The owner explicitly approved `af26914` including H05, H06, H07, H09 and H10. The foundation moved from `awaiting_review` to `approved`. H08 remains deferred until code growth warrants a split. The limitations recorded below still apply. Only preparatory feasibility work is authorized. HTTP Acquisition remains `pending`.

Updated README, roadmap, architecture, decisions and progress. Reviewed the documentation diff against `af26914` and retained the previous test results.

### 2026-12-12 — Offline foundation review corrections

**Authorization:** resolve the outstanding offline foundation findings and prepare the foundation for approval.
**Status:** the foundation remains `awaiting_review`. All work modules remain `pending`.
**HEAD before corrections:** `bed0604` records the roadmap and acquisition documentation separately.
**Files:** `pyproject.toml`, `src/soral/cli.py`, `src/soral/config.py`, `tests/test_cli.py`, `README.md`, `docs/DECISIONS.md`, and `docs/PROGRESS.md`.
**Corrections:** H05 sanitizes argument errors. H06 applies the same symlink checks to reads and writes. H07 uses `soral.__version__` for packaging and CLI output. H09 caps configuration input at 16 KiB. H10 applies D-014 to offline exit codes. See D-015.
**Verification:** `PYTHONPATH=src python3 -m unittest discover -s tests -v` passed all 9 tests on Linux with Python 3.15.2. A temporary wheel built offline with `setuptools.build_meta.build_wheel(".")` using setuptools 83.0.0 matched the distribution metadata, package version, and `python3 -m soral --version` at `0.1.0.dev1`. `git diff --check` passed.
**Limitations:** platform and interpreter combinations outside this environment were not tested. Symlink checks assume a trusted directory and do not secure concurrent path changes. Concurrent writers may overwrite one another.
**Deferred:** H08 until code growth warrants a split. No HTTP Acquisition work or PycURL feasibility experiments were performed.
**Next permitted action:** user review and explicit foundation approval.

### 2026-12-12 — HTTP Acquisition design decisions consolidated

**Authorization:** document the approved HTTP Acquisition requirements and preserve the existing connection policies.
**Status:** the offline foundation remains `awaiting_review`. All work modules remain `pending`.
**HEAD:** `4737d1a`.
**Files:** `AGENTS.md`, `README.md`, and all four documents under `docs/`.
**Decision:** D-014 records the initial requirements, including provisional transfer defaults and the focused validation required before committing to PycURL.
**Verification:** reviewed the documentation diff and cross-references. Application tests, network requests, and feasibility validation were outside this documentation task.
**Next permitted action:** address relevant foundation review findings before seeking foundation approval.

### 2026-12-12 — Roadmap reorganized by work module

**Authorization:** documentation update for the owner-approved roadmap and connection policies.
**Status:** the offline foundation remains `awaiting_review`. All work modules remain `pending`.
**HEAD:** `4737d1a`.
**Files:** `AGENTS.md`, `README.md`, `docs/ROADMAP.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, and `docs/PROGRESS.md`.
**Verification:** documentation diff and cross-reference review. Application tests were not run because this update changes documentation only.
**Next permitted action:** review the offline foundation or discuss pending acquisition decisions. Implementation of HTTP Acquisition requires explicit user authorization.

## Historical records

The entries below describe the previous roadmap and repository state at the time they were recorded.

### 2026-11-10 — Initial specification created

**Type:** documentation.
**Work:** drafted `ARCHITECTURE.md`, `ROADMAP.md`, `AGENTS.md`, `PROGRESS.md`, `DECISIONS.md`, and a root bootstrap `AGENTS.md`.
**Code tests:** none: no Soral code implemented.
**Document validation:** awaiting user review.
**Open decisions:** check the concrete feasibility of effective IP control with PycURL/libcurl; adjust size/timeout/concurrency parameters with tests; confirm Termux compatibility.

### 2026-11-10 — E1 started
**Authorization:** current request; E1 only. **Status:** `in_progress`. No stage approved.
**Initial check:** directory without Git or code, Python 3.13.15; gh authenticated as carlosbenavides23; repository query returned 404.
**Goal:** installable offline CLI, configuration, contracts, and tests. HTTP transport will not be implemented. **Risks:** configuration paths and untrusted data; errors and control sequences will be tested. **HEAD:** does not yet exist. No tests run yet.

### 2026-11-10 — E1 implementation and initial validation
**Status:** `in_progress`; HEAD does not yet exist. **Files:** `.gitignore`, `pyproject.toml`, `README.md`, `src/soral/`, `tests/test_cli.py`; internal documentation updated.
**Implemented:** offline CLI, TOML `warning` configuration, version, formats, initial contract, and sanitization. **Validation:** `python -m pip install -e .` succeeded (isolated build setuptools); `python -m unittest discover -s tests -v`: 4 tests OK; `soral --help`, `soral --version`, `soral version --format json | python -m json.tool` succeeded; `soral bad`: code 2, empty stdout and diagnostic stderr. `git check-ignore -v AGENTS.md internal-docs/AGENTS.md internal-docs/PROGRESS.md`: ignored. Tests use mocked connection blocking; no HTTP requests were made to targets.
**Risks:** configuration requires a trusted directory and concurrent writes may lose changes; initial schema requires audit before E2. **Pending:** review staging, commit, remote, and synchronization. **Learning:** `src/` separates installable code; `argparse` handles errors with exit code 2; `tomllib` reads TOML and atomic replacement prevents partially written files. Check with `soral config show --format json`.


### 2026-11-10 — E1 delivered for review
**Authorization:** current E1 request. **Previous -> new status:** `in_progress` -> `awaiting_review`; not approved. **HEAD:** initial state with no commits -> `d3ff932f45856b52d6d5639237c98002b4af2fe0`.
**Tracked files:** `.gitignore`, `.gitignore.example`, `README.md`, `pyproject.toml`, `src/soral/__init__.py`, `__main__.py`, `cli.py`, `config.py`, `contracts.py`, `tests/test_cli.py`. Local operational documentation updated: `PROGRESS.md`, `ROADMAP.md`, `DECISIONS.md`.
**Tests:** editable installation, four unittest tests, help, version, JSON, invalid arguments, and Git exclusion, as in the previous entry; `git diff --cached --check` and review of the prepared diff succeeded. `git ls-files` confirms exclusion of `AGENTS.md` and `internal-docs/`. `git push -u origin main` succeeded; private GitHub repository `https://github.com/carlosbenavides23/soral`, main branch `main`, clean tree.
**Pending audit:** tests on other systems/Python versions; race/symlink attacks in untrusted directories; complete system-level network isolation coverage; schema and warning for future active commands. HTTP was not implemented and no tests were made against target sites. Concurrent configuration writes may lose changes. D-011 documents proposed contracts.
**Learning:** `git check-ignore -v` shows the rule that excludes a file; `git ls-files` shows what is actually tracked. Editable installation links code from `src/` to the `soral` command.
**Next permitted action:** request audit and review of E1; do not start E2 without explicit authorization.
