# Soral — Decision log (lightweight ADR)

Decisions apply according to their recorded status. Implementation requires separate authorization.
**Format:** `ID`, date, status, decision, rationale, consequences, and alternatives.

## D-001 — Product name

- **Date:** 2026-11-10
- **Status:** agreed
- **Decision:** use **Soral** as the public name and `soral` as the executable. `hreq` is only a historical working name.
- **Rationale:** better ergonomics and name preference.
- **Consequence:** CLI, package, and documents use Soral. Final availability of the distribution name on PyPI is not guaranteed until publication.

## D-002 — Separation of acquisition / analysis

- **Date:** 2026-11-10
- **Status:** agreed
- **Decision:** `0.1.0` collects and inventories HTTP responses; analysis and inferences are deferred to `0.2.0`.
- **Rationale:** learn empirical coverage first and avoid unsupported classifications.
- **Consequence:** preserve provenance, coverage, and evidence states from the start.
- **Current applicability:** the separation remains agreed. D-012 supersedes the release boundaries.

## D-003 — Traditional CLI, no Rich or TUI

- **Date:** 2026-11-10
- **Status:** agreed
- **Decision:** readable plain text by default and JSON/JSONL for automation; `stdout` for data and `stderr` for diagnostics.
- **Rationale:** pipeline compatibility, low maintenance cost, and simplicity.
- **Alternatives rejected:** Rich as a dependency and interactive UI.

## D-004 — Mature network engine

- **Date:** 2026-11-10
- **Status:** originally agreed in principle. D-016 records final transport approval.
- **Decision:** PycURL/libcurl behind an adapter, without coding business logic directly against its callbacks.
- **Rationale:** reuse a mature HTTP/TLS implementation.
- **Open risk:** validate robust control of connections to effective IPs, compatibility by environment, and redirect handling.
- **Consequence:** validate feasibility before committing to PycURL. See D-014 for the validation scope and the response to material limitations.

## D-005 — Active request warning

- **Date:** 2026-11-10
- **Status:** agreed
- **Decision:** brief warning when starting network commands; once per process, on `stderr`, disableable persistently and temporarily. No warnings in offline operations.
- **Rationale:** avoid confusing HTTP acquisition with passive investigation without obstructing workflows.
- **Consequence:** disabling the warning never disables security limits.

## D-006 — Stages and audit

- **Date:** 2026-11-10
- **Status:** agreed
- **Decision:** one stage per authorization, prior acceptance criteria, tests and audit, mandatory pause before the next stage.
- **Current applicability:** D-012 applies the same authorization, testing, and review discipline to work modules.
- **Rationale:** auditable diffs, early failure detection, and avoiding development of the entire roadmap in a single step.

## D-007 — Persistent state outside AI context

- **Date:** 2026-11-10
- **Status:** agreed
- **Decision:** `PROGRESS.md` records changes, commits, tests, blockers, and next action; Git/code/tests are independent checks.
- **Rationale:** allow changing sessions/agents without losing decisions and progress.

## D-008 — Private documentation ignored by Git

- **Date:** 2026-11-10
- **Status:** agreed
- **Decision:** operational documents in `internal-docs/`, ignored by Git, with a root `AGENTS.md` also ignored that requires reading them.
- **Rationale:** decide later which documentation to publish.
- **Risks:** the folder is not included in clones or CI; `gitignore` does not protect secrets, encrypt, or back up; it requires a separate private backup. Nothing sensitive should go into Git, logs, or agent output.

> Historical record. The current repository tracks `AGENTS.md` and `docs/`. This roadmap update does not change documentation tracking or repository visibility.

## D-009 — Operational defaults

- **Date:** 2026-11-10
- **Status:** historical proposal. D-013 and D-014 govern the overlapping decisions.
- **Provisional decision:** HTTP(S), GET by default, redirects not followed, verified TLS, 10 s per request, no automatic retries, 5 concurrent in batches, secondary resources only with opt-in.
- **Rationale:** security and predictable behavior.
- **Current applicability:** the earlier timeout and concurrency figures do not establish current defaults. Secondary resource retrieval remains open.

## D-010 — Minimal dependencies

- **Date:** 2026-11-10
- **Status:** proposed, subject to review of the offline foundation and verification in the applicable modules
- **Provisional decision:** Python 3.11+, stdlib `argparse`/`tomllib`/`html.parser` and PycURL for transport.
- **Rationale:** avoid adding libraries when the stdlib suffices for the current scope.
- **Alternative:** evaluate an additional HTML parser if fixtures show significant limitations.

## Upcoming decisions

- Confirm minimum PycURL/libcurl capabilities and validate platform targets when portability and distribution work is authorized.

## Template for new decisions

```markdown
## D-NNN — Title
- **Date:** YYYY-MM-DD
- **Status:** proposed | agreed | rejected | superseded
- **Context:**
- **Decision:**
- **Alternatives:**
- **Risks / consequences:**
- **Approval / reference:**
```

## D-011 — Initial offline foundation contract
- **Date:** 2026-11-10
- **Status:** approved for the offline foundation on 2026-12-12, subject to the exit code updates in D-014 and D-015.
- **Decision:** schema version `1`; initial per-target result with `target`, optional typed `error` (`code`, `message`), and `schema_version`. Process codes 0 success, 1 reserved general failure, 2 usage/configuration, and 3 reserved partial success. Configuration supports boolean `warning`; JSONL emits one object per line.
- **Consequences:** network results do not yet exist; extending or changing the contract requires review and version control. Configuration must be stored in a trusted directory; concurrent writes may lose changes.

- **Current applicability:** D-014 defines the current exit code meanings. D-015 records their application to the offline foundation.

## D-012 — Development organized by work modules

- **Date:** 2026-12-12
- **Status:** agreed
- **Decision:** develop in this order: HTTP Acquisition, Information and Evidence Storage, Analysis, Experimentation and Calibration, User Experience, and Distribution.
- **Consequences:** modules have functional objectives and may be revisited based on experimentation. The roadmap sets no predefined release boundaries or deadlines. Security, correctness, appropriate testing, progress records, and decision records remain part of each module. Earlier modules must provide basic usability.
- **Approval:** the project owner approved the development strategy. Starting a module requires explicit authorization. At the time of this decision the foundation was `awaiting_review`. See D-015 for subsequent approval.
- **Supersedes:** the release scheduling in D-002 and the stage terminology in D-006. The underlying separation of responsibilities and review requirements remain in effect.

## D-013 — HTTP connection policies

- **Date:** 2026-12-12
- **Status:** agreed
- **Approval:** the project owner explicitly approved the policies below. Other acquisition decisions remain open.
- **Redirects:** interactive execution asks whether to follow each redirect. The default answer is no. `--follow` enables automatic following without prompts. Non-interactive execution without `--follow` does not follow redirects. The default maximum is five redirects. `--max-redirects` changes that limit. Security policies apply to every redirect.
- **Private and local destinations:** block by default. `--allow-private` explicitly permits these destinations. A blocked connection must explain the reason and how to permit access explicitly. This option leaves unrelated security protections in effect.
- **TLS verification:** verify certificates by default and explain verification failures. `--insecure` explicitly disables certificate verification and must produce a security warning. Do not offer interactive confirmation to disable verification.
- **Supersedes:** conflicting redirect and TLS defaults in D-009 and earlier proposals concerning access to private and local destinations.

## D-014 — HTTP Acquisition requirements

- **Date:** 2026-12-12
- **Status:** agreed. The initial limit values are provisional and may be adjusted during Experimentation and Calibration.
- **Approval:** approved for the design of HTTP Acquisition. D-013 continues to govern redirects, private and local destinations, TLS verification, and explicit security overrides. Implementation requires separate authorization.

### Requests and implicit behavior

- Support GET, HEAD, and OPTIONS initially. Default to GET and select the method with `--method`. Add methods when concrete requirements justify them.
- Identify Soral by name and version in the default User-Agent. Support `--user-agent` and custom request headers via `--header`, subject to security policy.
- Restrict requests and redirect destinations to HTTP and HTTPS. Exclude proxies inherited from the environment and defer explicit proxy support until justified. Avoid automatic credential loading from system configuration or `.netrc`, cookie session persistence across independent requests, and automatic retries after failures.

### Transfer limits and acquisition information

| Limit | Initial default | CLI option |
| --- | ---: | --- |
| Connection timeout | 5 seconds | `--connect-timeout` |
| Transfer timeout | 30 seconds | `--timeout` |
| Response body size | 10 MiB | `--max-body-size` |
| Accumulated response headers size | 128 KiB | `--max-header-size` |

All limits are configurable. Preserve information already received when a transfer is interrupted or reaches a limit. Mark the response as incomplete and retain the reason for interruption.

Collect the following when applicable and available:

- Original and final URLs, HTTP request method, request headers actually sent, and effective remote IP address.
- HTTP status code and protocol version, response headers and body, and redirect chain.
- TLS and certificate information, connection and transfer timings, received data size, and acquisition timestamp.
- Transfer completion status and associated errors.

Distinguish information collected internally from information shown to the user. D-017 records the approved initial contract.

### Output and Unix interoperability

- Show a concise, organized summary by default. Use consistent ordering, readable alignment, English labels, restrained styling, and clear sections. Avoid ASCII banners, excessive decoration, and unnecessary presentation dependencies.
- `--verbose` shows extended acquisition information, including headers and redirects. `--body` displays the received body. `--format json` and `--format jsonl` provide machine-readable output.
- Reserve stdout for results and send diagnostics, warnings, and prompts to stderr. Enable color automatically where appropriate for an interactive terminal, disable it on redirected or piped output, and respect `NO_COLOR`. Keep JSON and JSONL free of decoration and unrelated messages.
- Sanitize untrusted content displayed in the terminal. Keep non-interactive execution free of confirmation prompts. Support composition with standard Unix tools.

| Exit code | Meaning |
| --- | --- |
| `0` | Successful operation |
| `1` | Operational failure or security policy rejection |
| `2` | Invalid arguments or configuration |
| `3` | Partial result |

Complete HTTP responses such as 404 or 500 are valid acquisition results. Put detailed failure reasons in structured results.

### Delivery order and platforms

Implement individual URL acquisition, validate it, then add batch processing and concurrency within HTTP Acquisition. Introduce concurrency infrastructure when that work begins.

Linux is the primary platform, Windows is secondary, and macOS compatibility is for future validation. Fedora is the initial development and validation environment. Maintain portability where practical by avoiding unnecessary distribution-specific dependencies, external commands, shell assumptions, and separate OS implementations. Explain incompatible PycURL/libcurl environments in diagnostics.

### Testing and transport feasibility

Use controlled local HTTP and HTTPS servers as the primary basis for testing. Cover successful and unsuccessful HTTP statuses, redirect chains and loops, invalid certificates, slow responses, transfer size limits, interruptions, and destination security policies. Controlled tests must prevent unintended external connections, including from native libraries. Real network tests require explicit authorization and must be selective. Keep verification proportional to change and risk. Extended stability and resource consumption experiments belong to Experimentation and Calibration.

Before committing to PycURL, perform a small, controlled feasibility validation limited to the approved requirements. Check effective destination control and protection against DNS resolution bypasses, transfer limit enforcement, recovery of partial response information, availability of TLS information and connection timings, and individual redirect control. Report material limitations and evaluate alternatives before proceeding with implementation.

### Implementation and remaining validation

- The [architecture](ARCHITECTURE.md#task-2-transport-decisions) records destination enforcement and accounting. The Task 3 [validation record](PROGRESS.md#http-acquisition-task-3-delivered-for-review) records the controlled Linux checks.
- D-017 records the implemented batch behavior and output contract.
- Minimum supported builds and broader platform validation remain open.

## D-015 — Offline foundation review corrections

- **Date:** 2026-12-12
- **Status:** approved by the project owner on 2026-12-12 as part of the offline foundation at `af26914`.
- **Configuration:** limit reads to 16 KiB of UTF-8 TOML. Apply the same file and immediate-parent symlink checks on reads and writes. The trusted-directory assumption and atomic replacement remain in effect.
- **Diagnostics and exit codes:** sanitize parser errors before formatting. Following D-014, return `1` for I/O failures and symlink policy rejections and `2` for invalid arguments or configuration. Code `3` is reserved for partial results.
- **Version:** derive build metadata from `soral.__version__`, the same value reported by the CLI.

## D-016 — HTTP transport selection

- **Status:** approved by the project owner on 2026-12-12 following the [feasibility investigation](PYCURL-FEASIBILITY.md) at `e394880`.
- **Decision:** use PycURL/libcurl behind the adapter described in D-004. This resolves the transport selection in D-004, D-010 and D-014.
- **Scope:** the tested combination supports the required primitives with documented limitations. Minimum capabilities, portability and remaining validation cases stay open. Transport selection did not authorize HTTP Acquisition implementation. See D-017 for the subsequent task authorization.

## D-017 — Individual acquisition contract and implementation plan

- **History:** proposed on 2026-12-12. The project owner subsequently approved the [contract](ARCHITECTURE.md#contract-and-responsibilities), architecture and [implementation plan](ROADMAP.md#http-acquisition-implementation-plan-d-017).
- **Approved:** cumulative transfer time, decoded body and header budgets across redirect chains, excluding time awaiting interactive confirmation. Measure transferred, decoded and retained bytes independently and use null for unreliable measurements.
- **Approved:** redact sensitive metadata in every output mode and diagnostics. Preserve the original retained body bytes and disclose them explicitly with `--body`, using safe terminal representation and Base64 for JSON and JSONL. Use HTTP acquisition schema version 1, allow additive optional fields, and give explicit reasons for unavailable metadata. The owner approved exposing ordinary paths and standard header values under the [refined redaction policy](ARCHITECTURE.md#output-and-privacy).
- **Approved:** apply D-017 outcome and exit-code precedence. Detect redirect interactivity with stdin and stderr terminal availability, detect colors independently, and maintain D-014 Unix interoperability.
- **Authorization:** start HTTP Acquisition with Task 1 only and use `soral fetch` for the single-URL command. The owner approved Task 1 at `e3ca380`, then approved Task 2 at `d201f1f` and authorized Task 3. The owner approved Task 3 at `64fb159` and authorized targeted output refinements. The owner approved those refinements at `ce6d3ee` and authorized Task 4. The owner subsequently approved Task 4, including the final batch presentation at `0138e4f`, and approved closure of HTTP Acquisition.
- **Implementation:** Task 2 documents its initial address classification, socket and peer checks, and conservative header handling in the [architecture](ARCHITECTURE.md#task-2-transport-decisions). The [Task 3 validation record](PROGRESS.md#http-acquisition-task-3-delivered-for-review) describes the controlled production checks and their coverage. **Still open:** broader supported-build and platform verification. D-013 and D-014 remain authoritative.
- **Approved batch inputs and scheduling:** accept multiple positional URLs and line-based files through `--input FILE`, including stdin through `--input -`. Preserve duplicate targets. Default to five simultaneous acquisitions and allow `--concurrency N`. Emit results in completion order.
- **Approved batch policy:** disable interactive confirmations and use `--follow` for automatic redirects. Isolate each target's destination policy, budgets and state. Emit the configured network activity notice once per invocation.
- **Approved batch presentation:** start each text result with the sanitized and redacted original URL and separate consecutive results with a divider. Keep single-target and machine-readable formats unchanged.
- **Approved batch outcomes:** return 0 when all acquisitions complete, 1 when all fail, 2 for invalid input or configuration, 3 for mixed outcomes or any partial acquisition, and 130 on Ctrl+C. Stop pending work, cancel active transfers and preserve available results. The single-target result and exit semantics remain unchanged.

## D-018 — Information and Evidence Storage

- **Date:** 2026-12-12
- **Status:** completed and `approved`. The owner formally approved D-018 and all five tasks at validated checkpoint `df2c013` after the final independent verdict **APPROVED FOR OWNER ACCEPTANCE**. The [complete plan](EVIDENCE-STORAGE.md) is part of this decision.
- **Context:** D-017 selects one response and redacts presentation. Offline reuse requires the retained observations across redirects, including failures, without repeating requests. Preserve D-013 through D-017 protections, existing behavior without saving and independent acquisition outcomes.
- **A. Fidelity and privacy:** explicit `fetch --save DIRECTORY` preserves all available acquired metadata without presentation redaction and exact retained bodies. Retain ordered exchanges and selected-response identity, configured versus observed fields, missing reasons and runtime provenance. One private storage policy avoids irreversible loss of original values. Warn briefly on stderr. Evidence may contain credentials, cookies, tokens, personal information and other sensitive content. Keep ordinary output and diagnostics redacted and terminal-safe.
- **Storage and integrity:** use independent immutable UUIDv4 records grouped by run ID, versioned UTF-8 JSON manifests, binary artifacts and SHA-256 over each artifact and exact manifest bytes. Exclusive atomic publication, private permissions, safe descriptor-relative operations and explicit unfinished states protect local records. Digests cannot authenticate the producer or prevent coordinated replacement.
- **B. Limits:** one completion writer enforces 1 GiB per invocation (configurable via `--max-save-bytes`) and 4 MiB per manifest. On budget exhaustion stop scheduling, drain active transfers, publish only fitting results and preserve prior evidence. Report the stop and each unsaved result separately. Never emit acquisitions for unprocessed targets.
- **C. Commands:** offline `evidence list`, `show` and `verify` support text, JSON and JSONL. List compact blocks with redacted original URL, full ID, outcome, available HTTP status, retained size and acquisition time. Use optional save receipts and the plan's exit matrix. Keep TOML unchanged.
- **D. Consumption:** offline body display and the internal reader must deliver the exact verified bytes with bounded resources. Consume the same immutable buffer or protected verified snapshot. Never independently reopen the original for consumption.
- **Review corrections:** the owner authorized D18-R01 through D18-R08, including a limited D-017 transport error-classification correction. The independently enforced reader snapshot ceiling is 1 GiB (1,073,741,824 bytes) per read operation by default. Override it for body display with `evidence show --max-read-bytes BYTES`. Apply it before allocation and during copying. Incremental `evidence verify` supports larger artifacts without temporary snapshots.
- **Alternatives and costs:** explicit saving avoids automatic retention. Independent records avoid a shared run document and allow direct copying. Directory scans trade indexed queries for simplicity. SQLite adds central coordination and a hybrid adds orphan recovery without a current query requirement. Binary files avoid embedded Base64 expansion. Random IDs avoid URL leakage and content-based conflation. One writer trades throughput for bounded ordering and safe accounting. Signatures require a trust model beyond local integrity. Linux-first checks fail closed where filesystem guarantees are unavailable.
- **Execution:** after separate owner authorization one autonomous goal covers Tasks 1–5, including scoped integration, tests and documentation. Follow the plan's escalation rules. The [closure record](PROGRESS.md#2026-12-12--d-018-approved-and-completed) records owner approval and final validation.
