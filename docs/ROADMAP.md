# Soral — Development roadmap

Development follows the functional work modules below in order. Modules may be revisited when experimentation reveals limitations. The roadmap sets no deadlines or release boundaries.

The existing offline CLI foundation is `approved` at `af26914`. Preparatory feasibility work has separate authorization. See [PROGRESS.md](PROGRESS.md) for its implementation and review history.

## Work modules

1. **HTTP Acquisition** — Implement HTTP requests, connection policies, redirects, TLS verification, transfer limits, and error handling. The approved connection policies are recorded in [DECISIONS.md](DECISIONS.md#d-013--http-connection-policies). Follow the [approved acquisition requirements](DECISIONS.md#d-014--http-acquisition-requirements). Validate transport feasibility before committing to PycURL. Acquire an individual URL first, validate individual acquisition, then add batch processing and concurrency within this module.
2. **Information and Evidence Storage** — Preserve acquired responses, resources, metadata, and integrity information. Support offline verification and reuse of evidence.
3. **Analysis** — Extract and analyze relevant information from acquired web content and resources. Keep observations traceable to the evidence they came from and distinguish them from inferences.
4. **Experimentation and Calibration** — Evaluate analysis with controlled and real-world cases, identify limitations, measure results, and improve the analysis iteratively. Findings may lead to revisiting earlier modules.
5. **User Experience** — Refine commands, options, output, diagnostics, and overall usability. Basic usability remains part of earlier module work.
6. **Distribution** — Address packaging, installation, platform compatibility, public documentation, and release preparation.

All six modules are `pending`. Approval of the roadmap and acquisition design does not authorize implementation of HTTP Acquisition.

## Authorization and review

Only the project owner can authorize work on a new module or move a module to `approved`. Authorization applies to the agreed work in that module. Revisiting a module outside the current authorization also requires explicit approval.

`pending -> authorized -> in_progress -> implemented -> tested -> awaiting_review -> approved`

Other possible states are `blocked`, `changes_requested`, and `rejected`. When work reaches `awaiting_review`, stop and request review.

Security, correctness, and relevant testing are part of every module. Check both expected behavior and error cases. Controlled tests use local servers and fixtures. Real network tests require explicit authorization and must be selective. Extended stability and resource consumption experiments belong to Experimentation and Calibration.

Review the diff, affected contracts, and test results before requesting approval. Record exact checks and their results, note unverified behavior, and update [PROGRESS.md](PROGRESS.md) and [DECISIONS.md](DECISIONS.md) as applicable. Critical and high findings block approval until addressed and reviewed again. If a critical decision is unresolved, record the blocker and present the alternatives before proceeding with the affected work.

Keep the design as simple as the functional goal allows.
