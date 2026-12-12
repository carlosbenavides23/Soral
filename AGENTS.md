# Soral — Internal agent instructions

These operating instructions apply when the user authorizes the work and the agent reads this file from the repository root.

## Before any work

1. Read `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md`, and `docs/DECISIONS.md`.
2. Inspect the actual Git status, files, and tests; **do not** assume a progress claim is true without checking it.
3. Identify the latest `approved` work module and the module **expressly authorized** in the current request.
4. If the user asks only for planning, auditing, documentation, or explanation, **do not implement code**.
5. Before editing, briefly describe the scope, risks, and planned validation.

## Authorization and limits

- Work within the scope explicitly authorized for one module. Starting another module or revisiting one outside that scope requires separate user approval.
- Do not change `awaiting_review` to `approved`; that transition belongs to the user.
- Do not mix audits with unsolicited fixes: in audit mode, report findings and proposals; do not modify code without explicit authorization.
- Do not install new dependencies, publish packages, deploy, create releases, force push, or modify protected branches without authorization.
- Use local servers and fixtures for controlled tests and prevent unintended external connections, including from native libraries. Real network tests must be explicit, selective, and authorized.
- JavaScript execution, browser automation, form interaction, and defense evasion are outside the current roadmap.
- Document a proposed architectural change in `DECISIONS.md` as `proposed`; do not treat it as approved.

## Security (high priority)

- Active commands **send real HTTP requests**. The runtime warning must be brief, disableable, visible only for active commands, and sent to stderr.
- Follow the approved redirect, private destination, and TLS policies in `docs/DECISIONS.md`. Apply security policies at each redirect and retain unrelated protections when an explicit option changes a default.
- Never rely on DNS alone before connecting; ensure the effective connection destination is controlled to prevent rebinding and redirects to internal IPs. If the library cannot guarantee this, report a blocker.
- Enforce limits while streaming data, not only against `Content-Length`.
- Do not print sensitive cookie, token, or credential values in ordinary reports; escape untrusted content before displaying it.
- Prevent path traversal, accidental overwrites, and symlink problems when saving evidence.
- Do not conceal failures or claim that a 403 means a site was removed.

## Implementation standards

- Python 3.11+; `argparse` CLI (stdlib); `PycURL`/libcurl as the approved HTTP transport under D-016. Follow D-017 for the approved contract and implementation plan. HTTP Acquisition and all four tasks are completed and approved. The owner authorized D-018 under one autonomous goal. Information and Evidence Storage is now `awaiting_review`. Use `docs/EVIDENCE-STORAGE.md` for the five-task contract and acceptance criteria. The next permitted step is independent re-review of the corrective checkpoint. Final approval belongs exclusively to the owner. No Rich or TUI.
- Separate transport, network policy, static extraction, evidence, and presentation.
- Prefer small, clear solutions with explicit errors and typing where it improves understanding.
- Follow the Unix output rules in D-014 for stream separation, terminal color, prompts, and machine-readable output.
- Do not silently change public formats/contracts; version the schema and record the decision.
- Keep commits small and coherent within the module, without unrelated refactors.
- English is the official language for project documentation and agent instructions.

## Tests, verification, and auditing

- Use automated, functional and exploratory validation together. Use regressions for expected behavior and failure cases, exercise representative workflows through their normal entry points, and probe edge cases most likely to invalidate the guarantees.
- Scale validation to the scope, complexity and risk of the change. Record which guarantees were demonstrated through execution, which rest on source inspection, and which remain unverified.
- For the HTTP engine, also validate DNS/redirects/protocols, size limits, timeouts, TLS, and partial responses.
- Report exact commands run, actual results, and limitations. Do not invent tests or results.
- An audit must list findings by severity, location, reproduction scenario, impact, and recommendation; also state unverified coverage.
- Before requesting approval, stop, review the diff, and update documentation.

## Required persistent state

Update `docs/PROGRESS.md` at the end of each session with changes or when blocked, including:

- Work module and status (`in_progress`, `awaiting_review`, etc.), **without self-approval**.
- A concrete summary of changes, file paths, and the last observed commit/HEAD.
- Tests run, commands and results; pending tests.
- Security findings and unresolved limitations.
- The next permitted step **within the authorized module** or a review request.
- A brief educational note: new technical concepts and how to verify them.

Update `DECISIONS.md` if a new decision arises and `ROADMAP.md` only to reflect authorized statuses (without changing milestones or requirements for convenience).

## At the end of a work module

Summarize the deliverable, tests run, outstanding risks, modified files, `awaiting_review` status, and request for an audit. **Stop.** Do not start or prepare code for the next module.

## Context recovery

In a new session, reread the four documents and compare them with the repository. If project documentation is missing, point it out; **do not reconstruct supposed decisions based only on model memory**. If a module's status is uncertain, ask the user to confirm authorization before editing code.
