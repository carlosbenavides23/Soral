# Soral — Persistent progress

**Last updated:** 2026-11-10
**Target version:** `v0.1.0`
**Overall status:** E1 implemented and `awaiting_review`; no stages approved.
**Active stage:** E1 — `awaiting_review`.
**Last approved stage:** none.
**Verified HEAD / commit:** `d3ff932f45856b52d6d5639237c98002b4af2fe0` on `main`, synchronized with `origin/main`.

## Current summary

- Chosen name: **Soral**. Previous working name: `hreq` (do not use it in the new CLI).
- Product: active HTTP CLI, static inventory of web components, without TUI or Rich.
- Planned transport: PycURL/libcurl. Python 3.11+.
- `v0.1.0` acquires and structures evidence; `v0.2.0` will be reserved for analysis after actual coverage is known.
- Private documentation under `internal-docs/` proposed; root bootstrap rules under `AGENTS.md`.
- Pending: review and approval of these documents; **do not start E1 without explicit authorization**.

## Session log

### 2026-11-10 — Initial specification created

**Type:** documentation.
**Work:** drafted `ARCHITECTURE.md`, `ROADMAP.md`, `AGENTS.md`, `PROGRESS.md`, `DECISIONS.md`, and a root bootstrap `AGENTS.md`.
**Code tests:** none: no Soral code implemented.
**Document validation:** awaiting user review.
**Open decisions:** check the concrete feasibility of effective IP control with PycURL/libcurl; adjust size/timeout/concurrency parameters with tests; confirm Termux compatibility.

## Status by stage

| Stage | Status | Implementation | Tests | Audit | User approval |
| --- | --- | --- | --- | --- | --- |
| E1 — CLI and contracts | `awaiting_review` | implemented | 4 tests OK | pending | no |
| E2 — Secure HTTP | `pending` | not started | not run | pending | no |
| E3 — HTML inventory | `pending` | not started | not run | pending | no |
| E4 — Evidence and offline | `pending` | not started | not run | pending | no |
| E5 — Batches and release | `pending` | not started | not run | pending | no |

## Blockers and open questions

1. **Connection IP/DNS:** design a demonstrable way to enforce IP policies before connections, including DNS changes and redirects.
2. **PycURL availability:** validate installation by platform and libcurl versions without assuming Termux compatibility.
3. **JSON schema:** specify names and structure in E1 and freeze fixtures before E2.
4. **Internal directory format:** the Git-ignored folder requires a private backup independent of the repository.

## Mandatory template for new entries

```markdown
### YYYY-MM-DD — [Stage] [Summary]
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
