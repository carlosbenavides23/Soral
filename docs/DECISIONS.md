# Soral — Decision log (lightweight ADR)

**Status:** preliminary design decisions subject to approval before implementation.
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

## D-003 — Traditional CLI, no Rich or TUI

- **Date:** 2026-11-10
- **Status:** agreed
- **Decision:** readable plain text by default and JSON/JSONL for automation; `stdout` for data and `stderr` for diagnostics.
- **Rationale:** pipeline compatibility, low maintenance cost, and simplicity.
- **Alternatives rejected:** Rich as a dependency and interactive UI.

## D-004 — Mature network engine

- **Date:** 2026-11-10
- **Status:** agreed in principle
- **Decision:** PycURL/libcurl behind an adapter, without coding business logic directly against its callbacks.
- **Rationale:** reuse a mature HTTP/TLS implementation.
- **Open risk:** validate robust control of connections to effective IPs, compatibility by environment, and redirect handling.
- **Consequence:** if security cannot be demonstrated in E2, reconsider the adapter in a separate decision.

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

## D-009 — Operational defaults

- **Date:** 2026-11-10
- **Status:** proposed; verify in E2
- **Provisional decision:** HTTP(S), GET by default, redirects not followed, verified TLS, 10 s per request, no automatic retries, 5 concurrent in batches, secondary resources only with opt-in.
- **Rationale:** security and predictable behavior.
- **Pending:** validate final limits and their semantics through tests.

## D-010 — Minimal dependencies

- **Date:** 2026-11-10
- **Status:** proposed; verify in E1/E3
- **Provisional decision:** Python 3.11+, stdlib `argparse`/`tomllib`/`html.parser` and PycURL for transport.
- **Rationale:** avoid adding libraries when the stdlib suffices for the current scope.
- **Alternative:** evaluate an additional HTML parser if fixtures show significant limitations.

## Upcoming decisions

- Define exit codes and JSON schema v1.
- Define exact semantics of `--save`, `--output`, and partial files.
- Define conditions that allow access to local laboratory targets.
- Confirm minimum PycURL/libcurl version and tested platforms.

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

## D-011 — Initial E1 contract
- **Date:** 2026-11-10
- **Status:** proposed; pending user audit.
- **Decision:** schema version `1`; initial per-target result with `target`, optional typed `error` (`code`, `message`), and `schema_version`. Process codes 0 success, 1 reserved general failure, 2 usage/configuration, and 3 reserved partial success. Configuration supports boolean `warning`; JSONL emits one object per line.
- **Consequences:** network results do not yet exist; extending or changing the contract requires review and version control. Configuration must be stored in a trusted directory; concurrent writes may lose changes.
