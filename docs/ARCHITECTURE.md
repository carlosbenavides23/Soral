# Soral — Architecture

**Status:** initial proposal for review; does not authorize implementation.
**Target version:** `0.1.0`
**Last reviewed:** 2026-11-10
**Scope:** HTTP acquisition and static web resource inventory CLI.

## 1. Purpose and limits

Soral is a CLI tool for **active** HTTP/HTTPS reconnaissance. It makes real requests to targets, receives responses, and builds a reproducible inventory of the components found. Version 0.1.0 **does not classify phishing**, analyze code intent, execute JavaScript, render a dynamic DOM, or imitate a browser.

The primary goal is for the same acquisition to support a future `0.2.0` for static analysis and correlation **without repeating requests when saved evidence exists**.

### Invariants

1. **Acquisition is explicit:** no URL found in HTML is automatically requested except when a bounded retrieval option is enabled.
2. **Evidence does not imply execution:** `referenced`, `fetched`, `saved`, and `observed_in_response` are distinct states.
3. **Results are data:** `stdout` contains results; `stderr` contains warnings, progress, and diagnostics.
4. **No TUI:** plain text, JSON, and JSONL; do not use Rich, interactive menus, or bars that rewrite the terminal.
5. **Security limits are enforced in code**, not just warnings.
6. **No external connection in automated tests:** use local servers and synthetic fixtures.
7. **One authorized stage at a time**: milestones and reviews are in `ROADMAP.md`.

## 2. Layered architecture

```text
CLI / Argument parsing (stdlib argparse)
  ├── Configuration loader (TOML + CLI + defaults)
  ├── Output adapters (text | json | jsonl)
  └── Application use cases (scan | check | headers | fetch)
         ├── URL & network policy
         ├── HTTP transport adapter (PycURL -> libcurl)
         ├── Response classification
         ├── Static HTML inventory (stdlib HTMLParser, initially)
         └── Evidence persistence (JSON + bytes + SHA-256)
```

Separate the HTTP client from use cases so business logic **does not depend** on PycURL constants/callbacks. An `HttpResponse`/`TransferResult` DTO will contain requested and final URLs, redirect history if applicable, HTTP status, multivalue headers, observed content type, bounded data, metrics, remote IP when obtained, typed error, and truncation flags. Failed requests also produce a structured result.

### Dependencies

- **Python 3.11+**: typing, CLI with `argparse`, TOML config with `tomllib`, JSON/CSV, hashing, and tests with `unittest` (or `pytest` only as a development dependency if justified).
- **PycURL + libcurl**: HTTP transport, TLS security, transfer measurements, Multi mode for batches.
- **Initial HTML parsing**: standard library `html.parser`. If a corpus demonstrates limitations that affect results, separately propose another library; do not add it in advance.

Support for HTTP/2, HTTP/3, DoH, and certain TLS features depends on the actual libcurl build. The CLI must expose its versions/capabilities through `soral version` (and record them in evidence), without assuming absent features exist.

## 3. HTTP contract v0.1.0

| Aspect | Initial contract |
| --- | --- |
| Accepted protocols | `http` and `https` only; verify the initial protocol and each redirect |
| `scan`/`fetch` method | `GET` |
| `headers` method | `HEAD` with an indication that some servers treat it differently from `GET` |
| `check` method | `GET` with a bounded body to distinguish available content; explicit `HEAD` mode |
| Redirects | Disabled by default; `--follow` option with a finite maximum and validation of each hop |
| TLS | Certificate and hostname verification always enabled by default; do not add `--insecure` in v0.1.0 |
| Timeout | 10 s total per request, with a separate, shorter connection timeout |
| Retries | None automatically in v0.1.0 |
| Concurrency | 5 concurrent tasks by default for batches; configured and documented upper limit |
| User-Agent | Honest, configurable Soral identity; do not impersonate browsers by default |
| Secondary resources | Inventory references only; `--fetch-resources` enables explicit bounded retrieval |
| Cookies | Record `Set-Cookie` metadata with redaction by default; do not reuse sessions between targets by default |
| Proxy | Defer until safe proxy and DNS semantics are defined; do not promise SSRF protection behind a proxy |
| Storage | `--save` creates artifacts; structured stdout output does not require persisting bodies |

**Proposed limits to review during implementation**, not irrevocable constants: main HTML 2 MiB, secondary resource 5 MiB, 20 resources per target, 2 redirects only with `--follow`, aggregate size 25 MiB per target. Enforce limits during transfer through callbacks/byte counters even without `Content-Length`; explicitly truncate and report `truncated=true`. Also control timeouts and total batch volume; do not persist partial bodies as complete.

### DNS, redirects, and SSRF

- Reject schemes other than HTTP(S), credentials embedded in URLs, and unsupported ambiguous addresses.
- Block loopback, link-local, private ranges, multicast, unspecified, and special ranges by default according to an explicit IPv4/IPv6 policy. Laboratory mode for local targets, if added, will require a clear option and will **not** automatically open all forbidden destinations.
- Hostname verification before the request alone is insufficient because of DNS rebinding and resolution changes. The adapter must control/validate the **effective IP selected for connection**, including each redirect hop and IPv4/IPv6 family. If it cannot guarantee this safely, block that path or defer the feature. Test it explicitly.
- Disable automatic libcurl redirects when they prevent validation of each hop; alternatively, perform hops manually with intermediate validation.
- Prevent proxies from bypassing destination policy in the first version.
- Define and test whether a URL contains credentials, fragments, Unicode in the hostname, unusual ports, or bracketed IPv6.
- Do not automatically use robots/sitemap or probe unmentioned paths; additional access requires an explicit flag.

### Downloads and types

Do not assume `Content-Type` faithfully represents the bytes. Record the declared value and, if useful, a limited content classification without treating it as absolute proof. Distinguish `timeout`, `dns_error`, `tls_error`, `connection_error`, `blocked_by_policy`, `http_response`, `size_limit`, `parse_error`, and `unsupported_content`. HTTP 403 means **access denied for that request**, not that the domain was removed.

## 4. Inventory contract

### Categories v0.1.0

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

Do not infer `executed` or `observed_browser_request` in v0.1.0. For inline scripts use `observed_in_response` and record origin `html_inline` instead of a false independent download.

### Minimum fields for each resource

`id`, `category`, `source_artifact_id`, `source_location`, `raw_reference`, `resolved_url` (if resolvable), `origin_relation` (same-origin/cross-origin/unknown), `state`, `request_id` (if requested), `declared_mime`, `observed_mime` (if applicable), `size_bytes` (if retrieved), `sha256` (if bytes are available and complete), `saved_path` (relative path only if saved), `error`, and `truncated`.

Avoid including credentials, tokens, complete cookies, or personal data without redaction. Escape/normalize control characters and ANSI sequences before printing strings received from the network.

## 5. Output and CLI

Target commands (the corresponding stage determines when they exist):

```text
soral scan URL [-f FILE] [--fetch-resources] [--save] [--format text|json|jsonl]
soral check URL [-f FILE] [--method GET|HEAD] [--format text|json|jsonl]
soral headers URL [--format text|json]
soral fetch URL [--save] [--output PATH] [--format text|json]
soral config show|set KEY VALUE
soral version
```

`URL` and `-f FILE` must have unambiguous exclusion or combination rules. The examples above are the **desired contract**, not implemented commands.

- Simple, readable text, without tables requiring fixed terminal width. No mandatory external renderer.
- JSON: a single valid document without banner or progress on stdout.
- JSONL: one object per line for batches; per-target errors are also represented as objects.
- `--quiet` removes noncritical diagnostic messages, it does **not** transform the semantic format.
- Warning when starting a command that generates traffic, once on stderr: `hreq` must not appear in any message; use `soral`. Short text: `Soral makes real HTTP requests; servers may log your activity.` and instruction to disable it using `soral config set warning false`.
- Offline commands do not display a network warning or create connections.
- Exit codes to define and freeze before completing stage 1: success; usage/config error; general error; partial batch success. Do not use the HTTP code (403/404) as the process exit code by default.
- For pipelines, any permission/file/config error must go to stderr; if a batch entry fails, do not corrupt JSON/JSONL.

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

The exact JSON v1 schema must be frozen in stage 1/2 with contract fixtures; incompatible changes require a new `schema_version`.

## 7. Tests and design criteria

- Unit tests for parser, normalization, sanitization, and outputs.
- Controlled local HTTP for redirects, test TLS when appropriate, false/missing `Content-Length`, chunked responses, huge resources, errors, cookies, encoding, multiple headers, and malformed URLs.
- Realistic static HTML fixtures, including empty SPA-like pages; do not attribute JS-generated elements to them.
- Security tests for DNS rebinding or simulated resolution/connection; do not accept destination security based only on prior resolution.
- Offline integration tests for persistence, loading, and inventory replay.
- Check that redirected JSON/JSONL stdout is valid and stderr is not mixed in.
- Audits separate from the implementing agent with findings categorized by severity, evidence, impact, and reproduction.

## 8. Out of scope for v0.1.0

Phishing detection, operator attribution, JavaScript execution, headless browser, screenshots, form interaction, credential submission, deep crawling, WAF/CAPTCHA bypass, offensive testing, evasion, secret extraction, dynamic analysis, and threat rule engines. `v0.2.0` will only be designed with real evidence of the limits and artifacts of v0.1.0.

## 9. Technical references

- libcurl documentation: https://curl.se/libcurl/
- libcurl security: https://curl.se/docs/security.html
- PycURL: https://pycurl.io/docs/latest/
- Codex project instructions: https://learn.chatgpt.com/docs/agent-configuration/agents-md
