# Soral — Controlled roadmap

**Status:** plan for review. **Immediate goal:** `v0.1.0` (acquisition and inventory, no phishing analysis).
**Policy:** exactly **one user-authorized stage at a time**. An implemented stage is NOT equivalent to an approved stage.

## 1. State machine

`pending -> authorized -> in_progress -> implemented -> tested -> awaiting_review -> approved`

Alternative branches: `blocked`, `changes_requested`, `rejected`. Only the user changes a stage to `authorized` and `approved` by explicit instruction. Codex may mark stages up to `awaiting_review`; it does **not** interpret an earlier message or automatic completion as permission to continue.

## 2. Mandatory exit gate per stage

To close a stage as `awaiting_review`, the agent must:

1. Deliver an executable increment limited to the authorized goal.
2. Run relevant tests; document exact commands, results, and environmental constraints.
3. Check errors and hostile inputs, not only the happy path.
4. Update `PROGRESS.md` (including changed files, commit/HEAD, blockers, tests, and next action).
5. Record decisions or contract changes in `DECISIONS.md`; do not self-approve substantive changes.
6. Report what was **not** tested and why; never report tests not run as passed.
7. Stop before the next stage. Do not automatically create a merge or release.

Audits may have a separate session/order and must review only the stage scope and relevant dependencies. Critical/high findings block approval until fixed and reaudited.

## 3. v0.1.0 stages

### E1 — CLI foundation and data contracts

**Status:** `awaiting_review`
**Goal:** an installable skeleton with verifiable options and formats; zero network requests.

**Implement:**
- Python package `soral` and `soral` entry point.
- `argparse` + TOML configuration (`tomllib`), precedence CLI > config > defaults.
- `--help`, `version`, `config show/set`, `--format text|json|jsonl` flag where applicable.
- Short warning message on stderr for future network commands, persistence of `warning=false`.
- Initial schemas `schema_version`, per-target results, typed error and schema version.
- Sanitization of text from untrusted data and exit code conventions.
- Tests for parsing, configuration, JSON/JSONL output, stderr and ANSI sequences.

**Acceptance criteria:** local installation works; consistent help; valid JSON and JSONL without contamination; configuration persists safely; no test command makes external requests; documentation reflects actual behavior.

**Do not implement:** PycURL, real networking, HTML parser, phishing analysis.

### E2 — Secure HTTP engine + basic commands

**Status:** `pending`
**Goal:** verifiable and secure HTTP/HTTPS transport before inventory.

**Implement:**
- PycURL/libcurl adapter for GET and HEAD, with buffer, callback, exception, and resource management.
- Allowed protocol control, URL validation, special destinations/IPs, DNS, and redirects.
- Timeout, streaming byte limit, TLS verification, available measurements, response, and typed errors.
- `check`, `headers`, and `fetch` commands (without secondary resources), with text/json formats.
- Local test HTTP and fixtures for 200/403/404, redirects, restricted IPs, repeated headers, timeout, false `Content-Length`, large body, interruptions, and TLS.

**Acceptance criteria:** no forbidden destination is connected to through normal paths or redirects; output distinguishes HTTP responses from transport errors; downloads exceeding the limit are aborted; safe handling of files and URLs; automated regressions pass. If effective IP validation is not robust, stop and escalate the decision instead of declaring E2 complete.

**Do not implement:** HTML inventory, Multi concurrency, crawling, analysis.

### E3 — Static page inventory

**Status:** `pending`
**Goal:** `scan URL` returns a reliable inventory of what was observed in HTML **without downloading secondary resources**.

**Implement:**
- Extraction of title, metadata, external/inline scripts, CSS, forms and controls, links, images, iframes, and other declared resources.
- Relative URL resolution using the effective base URL and `base href`, without treating references as connections.
- States `referenced`, `observed_in_response`, `unavailable`, and finding provenance.
- Support for malformed HTML, documented encodings, fragments, and SPA-like pages.
- `text/json` output; fixtures with expected results per component.

**Acceptance criteria:** deterministic inventory on fixtures; inline scripts do not appear as downloaded files; no form is submitted; default `scan` request count is one (unless redirects were explicitly enabled); no JavaScript execution is claimed.

**Do not implement:** risk analysis, automatic dependency downloading, interpretation of JS behavior.

### E4 — Resource acquisition + offline persistence

**Status:** `pending`
**Goal:** preserve HTML and selected resources with provenance and hashes.

**Implement:**
- Explicit `--fetch-resources`, per-file/target limits, and allowed resource types; do not follow navigation links.
- `--save` with `manifest.json`, artifacts, and SHA-256 hashes; versioned schema.
- Safe name and path handling; atomic or exclusive writes; default redaction of sensitive data.
- Offline reading and verification of a saved inventory; reproducibility without traffic.
- Tests for duplicate references, partial failures, limits, cross-origin resources, paths, and symlinks.

**Acceptance criteria:** hashes match saved bytes; truncated artifacts are identified; offline mode uses no network; a partial failure does not corrupt evidence; extra resources are not requested unless enabled.

**Do not implement:** threat correlation or classification.

### E5 — Batches, concurrency, hardening, and release candidate

**Status:** `pending`
**Goal:** run repeatable inventories at moderate scale in a controlled way.

**Implement:**
- `-f urls.txt`, documented validation/deduplication, `--format jsonl`, and partial success per target.
- libcurl Multi adapter; maximum concurrency and rate; cancellation, Ctrl+C handling, and cleanup.
- Tests for redirected output, result order/documentation of order, memory/load, and isolated failures.
- Packaging verification, usage documentation, and independent security audit.

**Acceptance criteria:** configured limits are not exceeded; a batch with failures retains other results; JSONL is parseable line by line; reproducible offline tests; all critical/high findings resolved; manual review and user approval.

**Do not implement:** v0.2.0 or opportunistically added features.

## 4. Audit policy

At the end of each stage: (a) review the diff against the previous approved state; (b) review input/output contracts; (c) check negative tests; (d) run manual validation commands; (e) create a findings list; (f) fix within the same stage if changes are approved; (g) repeat tests and request another review. The auditing agent must attempt to refute guarantees, not merely list successes. Do not rely solely on the implementer's report.

## 5. Possible v0.2.0 (NOT authorized)

With empirical v0.1.0 data: research coverage and errors, specify rules, static JS analysis, correlation among resources/hashes and reports, distinguishing observed fact from inference. Design only after reviewing real cases and false positives.

## 6. Scope control

If implementation encounters an unresolved critical decision: **record the blocker, propose alternatives, explain risks, and stop the affected work**. Independent activities within the authorized stage may continue; do not silently invent a policy.
