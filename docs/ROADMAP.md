# Soral — Development roadmap

Development follows the functional work modules below in order. Modules may be revisited when experimentation reveals limitations. The roadmap sets no deadlines or release boundaries.

The existing offline CLI foundation is `approved` at `af26914`. The separately authorized feasibility investigation is recorded at `e394880`. See [PROGRESS.md](PROGRESS.md) for its implementation and review history.

## Work modules

1. **HTTP Acquisition** — Implement HTTP requests, connection policies, redirects, TLS verification, transfer limits, and error handling. The approved connection policies are recorded in [DECISIONS.md](DECISIONS.md#d-013--http-connection-policies). Follow the [approved acquisition requirements](DECISIONS.md#d-014--http-acquisition-requirements). The owner selected PycURL/libcurl in D-016. Acquire an individual URL first, validate individual acquisition, then add batch processing and concurrency within this module.
2. **Information and Evidence Storage** — Preserve acquired responses, resources, metadata, and integrity information. Support offline verification and reuse of evidence.
3. **Analysis** — Extract and analyze relevant information from acquired web content and resources. Keep observations traceable to the evidence they came from and distinguish them from inferences.
4. **Experimentation and Calibration** — Evaluate analysis with controlled and real-world cases, identify limitations, measure results, and improve the analysis iteratively. Findings may lead to revisiting earlier modules.
5. **User Experience** — Refine commands, options, output, diagnostics, and overall usability. Basic usability remains part of earlier module work. D-018 owner validation recorded deferred presentation observations in `docs/PROGRESS.md` for this module.
6. **Distribution** — Address packaging, installation, platform compatibility, public documentation, and release preparation.

HTTP Acquisition and Information and Evidence Storage are completed and `approved`. The remaining four modules are `pending`.

## HTTP Acquisition implementation plan (D-017)

All four tasks are completed and approved. Task 4 approval includes the final batch presentation at `0138e4f`. The [approved contract](ARCHITECTURE.md#contract-and-responsibilities) and [feasibility record](PYCURL-FEASIBILITY.md) define the scope for review.

| Order and objective | Acceptance and focused checks |
| --- | --- |
| 1. Individual URL contract and CLI | Integrate the request and result types with CLI parsing and output. Verify request settings, outcome mapping and presentation with synthetic complete, partial and failed results. Check repeated fields, missing data, binary round trips, redaction, terminal controls, pipes and exit codes. Existing offline commands retain their behavior. |
| 2. Individual acquisition and safety | Connect the single-URL use case to the policy and transport adapter. Keep redirect decisions in the use case and transfer interruption in the adapter. Require D-013 policy compliance before any connection and for every redirect. Reject paths without enforceable destination control. Require bounded incomplete results, meaningful reasons and distinct timeout phases. Check allowed and denied decisions, exhausted budgets, TLS failures and interrupted data against the contract. |
| 3. Validate individual acquisition | Use isolated fixtures and observe whether forbidden endpoints receive connections. Cover IPv6 pinning, changed resolution, connection reuse, inherited proxies and redirect budget boundaries. Check compressed prefixes, repeated headers and status versus completion. Verify metadata availability on supported builds, including TLS details and header fidelity for any claimed protocol. Record unsupported combinations and stop affected work on material gaps. |
| 4. Batch processing and concurrency | Only after individual validation and review of batch semantics. Require isolated per-target state, bounded resource use, predictable cancellation, parseable JSONL and consistent mixed-result reporting. Check representative mixed outcomes, cancellation and absence of cross-target data leakage. |

## Information and Evidence Storage implementation plan (D-018)

All five tasks are completed and approved by the owner at validated checkpoint `df2c013`. The final independent review and validation are recorded in [PROGRESS.md](PROGRESS.md#2026-12-12--d-018-approved-and-completed).

1. Define the evidence contract and integrate ordered acquisition history.
2. Implement private, bounded filesystem storage and exclusive publication.
3. Implement offline reading, enumeration, verification and verified consumption.
4. Integrate the CLI, receipts and budget-aware batch scheduling.
5. Validate, document and stop at `awaiting_review` for independent audit.

Analysis and subsequent modules remain pending and require separate owner authorization.

## Authorization and review

Only the project owner can authorize work on a new module or move a module to `approved`. Authorization applies to the agreed work in that module. Revisiting a module outside the current authorization also requires explicit approval.

`pending -> authorized -> in_progress -> implemented -> tested -> awaiting_review -> approved`

Other possible states are `blocked`, `changes_requested`, and `rejected`. When work reaches `awaiting_review`, stop and request review.

Security, correctness, and relevant testing are part of every module. Combine automated regression tests, representative functional checks and focused exploratory validation. Scale the coverage to the scope, complexity and risk of the change. Check both expected behavior and error cases. Controlled tests use local servers and fixtures. Real network tests require explicit authorization and must be selective. Extended stability and resource consumption experiments belong to Experimentation and Calibration.

Review the diff, affected contracts, and test results before requesting approval. Record exact checks and their results, note unverified behavior, and update [PROGRESS.md](PROGRESS.md) and [DECISIONS.md](DECISIONS.md) as applicable. Critical and high findings block approval until addressed and reviewed again. If a critical decision is unresolved, record the blocker and present the alternatives before proceeding with the affected work.

Keep the design as simple as the functional goal allows.
