# Soral — Architecture

**Status:** proposed design for review, with approved connection and acquisition requirements recorded in D-013 and D-014. Implementation requires separate authorization.
**Last updated:** 2026-12-12
**Scope:** HTTP acquisition, evidence storage, and analysis of web content and resources.

## 1. Purpose and limits

Soral is designed as a CLI for active HTTP/HTTPS reconnaissance. The current implementation is the approved offline foundation (`af26914`).

Acquisition produces responses and metadata that storage can preserve. Analysis can use that evidence without repeating requests. Experimentation and Calibration evaluates the analysis and can inform revisions to earlier modules. The [roadmap](ROADMAP.md) defines the work order and authorization process.

### Invariants

1. **Acquisition is explicit:** no URL found in HTML is automatically requested except when a bounded retrieval option is enabled.
2. **Evidence does not imply execution:** `referenced`, `fetched`, `saved`, and `observed_in_response` are distinct states.
3. **Results are data:** `stdout` contains results; `stderr` contains warnings, progress, diagnostics, and interactive prompts.
4. **No TUI:** plain text, JSON, and JSONL; do not use Rich, menu-based interfaces, or bars that rewrite the terminal.
5. **Security limits are enforced in code**, not just warnings.
6. **Controlled tests prevent unintended external connections:** use local servers and synthetic fixtures. Real network tests require explicit authorization.
7. **Explicit authorization for each work module.** See `ROADMAP.md` for scope and review rules.

## 2. Layered architecture

```text
CLI / Argument parsing (stdlib argparse)
  ├── Configuration loader (TOML + CLI + defaults)
  ├── Output adapters (text | json | jsonl)
  └── Application use cases (command layout pending)
         ├── URL & network policy
         ├── HTTP transport adapter (PycURL/libcurl candidate)
         ├── Response classification
         ├── Evidence persistence (JSON + bytes + SHA-256)
         └── Static inventory and analysis (stdlib HTMLParser initially)
```

Separate the HTTP client from use cases so business logic **does not depend** on PycURL constants/callbacks. A transport result carries acquisition information, completion status, and associated errors independently of presentation. D-014 defines what to collect. The exact data model and schema remain open.

### Dependencies

- **Python 3.11+**: typing, CLI with `argparse`, TOML config with `tomllib`, JSON/CSV, hashing, and tests with `unittest` (or `pytest` only as a development dependency if justified).
- **PycURL + libcurl**: candidate for HTTP transport, subject to D-014 feasibility validation. The batch implementation remains open.
- **Initial HTML parsing**: standard library `html.parser`. If a corpus demonstrates limitations that affect results, separately propose another library; do not add it in advance.

Support for HTTP/2, HTTP/3, DoH, and certain TLS features depends on the actual libcurl build. The CLI must expose its versions/capabilities through `soral version` (and record them in evidence), without assuming absent features exist.

## 3. HTTP acquisition

[D-013](DECISIONS.md#d-013--http-connection-policies) governs redirects, private and local destinations, TLS verification, and explicit overrides. [D-014](DECISIONS.md#d-014--http-acquisition-requirements) defines supported methods, transfer limits, acquisition information, request identification, implicit network behavior, and the validation sequence.

Network policy applies to the effective destination and every redirect. Transport enforces limits during transfer, including when `Content-Length` is absent or inaccurate, and preserves received information with its completion status. Exact destination enforcement, byte accounting, and accounting across redirect chains remain open.

### Downloads and types

Do not assume `Content-Type` faithfully represents the bytes. Record the declared value and, if useful, a limited content classification without treating it as absolute proof. Distinguish `timeout`, `dns_error`, `tls_error`, `connection_error`, `blocked_by_policy`, `http_response`, `size_limit`, `parse_error`, and `unsupported_content`. HTTP 403 means **access denied for that request**, not that the domain was removed.

## 4. Analysis and inventory

Analysis works from acquired content and, when available, saved evidence. Experimentation and Calibration evaluates these results using controlled and real-world cases. The evidence format and the analysis scope are decisions for their respective modules.

### Proposed categories

- Main document: original/effective URL, HTML title, declared/detected encoding when possible, relevant meta and headers.
- JavaScript: `script src`, inline scripts (location, size, or hash if retrieved as bytes); `type`, `async`, `defer`, `integrity` attributes when present.
- CSS: `link rel=stylesheet`, inline `style`, and URLs referenced by CSS if explicitly analyzed.
- Forms: `method`, `action`, control names/types, without submitting forms or recording sensitive values.
- Links: `a href`, `link` references, canonical, and other links noted with context.
- Resources: `img`, `source`, `video`, `audio`, `iframe`, `object`, icons, manifests, and fonts only if present in received HTML/CSS.
- Cookies: `Set-Cookie` names and attributes; **no** session values in ordinary results.
- Security/transport: HTTP code, headers, redirect location, timings, and TLS according to available capabilities.

### State model per artifact

| State | Meaning | What it does NOT demonstrate |
| --- | --- | --- |
| `referenced` | URL/path mentioned in received content | That a request was made |
| `fetched` | A request was made and response/body received as recorded | That a browser executed the resource |
| `saved` | Bytes preserved locally, with verifiable hash and integrity | That the resource is malicious |
| `unavailable` | Error, block, limit, missing data, or resource outside coverage | That the resource does not exist |

Do not infer `executed` or `observed_browser_request` from static analysis. For inline scripts use `observed_in_response` and record origin `html_inline` instead of a false independent download.

### Minimum fields for each resource

`id`, `category`, `source_artifact_id`, `source_location`, `raw_reference`, `resolved_url` (if resolvable), `origin_relation` (same-origin/cross-origin/unknown), `state`, `request_id` (if requested), `declared_mime`, `observed_mime` (if applicable), `size_bytes` (if retrieved), `sha256` (if bytes are available and complete), `saved_path` (relative path only if saved), `error`, and `truncated`.

Avoid including credentials, tokens, complete cookies, or personal data without redaction. Escape/normalize control characters and ANSI sequences before printing strings received from the network.

## 5. Output and CLI

The CLI separates presentation from the information collected internally. The approved summary, `--verbose`, `--body`, JSON and JSONL output, Unix stream rules, and exit codes are defined in [D-014](DECISIONS.md#d-014--http-acquisition-requirements). The active command layout and output schema remain open. Only the existing offline commands are implemented.

Keep the active request notice specified in D-005 separate from the security warning required by D-013. The planned notice is `Soral makes real HTTP requests; servers may log your activity.` and can be disabled with `soral config set warning false`. Offline commands do not display a network notice or create connections.

## 6. Evidence: initial schema

Explicit saving within a controlled investigation directory, for example:

```text
soral-output/<run-id>/
  manifest.json
  targets/<target-id>/
    response.bin
    response.headers.json
    inventory.json
    resources/<resource-id>.bin
```

`run-id`/`target-id` must not be constructed unsafely from URL strings. Use stable/sanitized names and independent identifiers to prevent traversal, collisions, or overwrites. Write files safely (prefer exclusive/atomic creation), and do not follow unexpected symlinks in output paths.

`manifest.json` must contain `schema_version`, `tool_version`, `libcurl_version`, UTC timestamp, effective parameters without secrets, completeness status, target identifiers, and errors. Record binary artifacts with size, SHA-256, and relationship to the original response. Truncated bodies may have a hash to check partial bytes, but `complete=false`; do not confuse their hash with the complete resource.

Define contract fixtures for the applicable modules before stabilizing their schemas. Incompatible changes to a stable schema require a new `schema_version`.

## 7. Tests and design criteria

- Unit tests for parser, normalization, sanitization, and outputs.
- Follow D-014 for controlled acquisition tests and feasibility validation. Use focused cases such as absent or inaccurate `Content-Length`, repeated headers, and partial responses when relevant to the change.
- Realistic static HTML fixtures, including empty SPA-like pages; do not attribute JS-generated elements to them.
- Security tests for DNS rebinding or simulated resolution/connection; do not accept destination security based only on prior resolution.
- Offline integration tests for persistence, loading, and inventory replay.
- Check that redirected JSON/JSONL stdout is valid and stderr is not mixed in.
- Audits separate from the implementing agent with findings categorized by severity, evidence, impact, and reproduction.

## 8. Scope boundaries

The current roadmap does not authorize phishing detection, operator attribution, JavaScript execution, headless browsers, screenshots, form interaction, credential submission, deep crawling, WAF/CAPTCHA bypass, offensive testing, evasion, secret extraction, dynamic analysis, or threat rule engines. Analysis scope and findings should be informed by available evidence and evaluation results.

## 9. Technical references

- libcurl documentation: https://curl.se/libcurl/
- libcurl security: https://curl.se/docs/security.html
- PycURL: https://pycurl.io/docs/latest/
- Codex project instructions: https://learn.chatgpt.com/docs/agent-configuration/agents-md
