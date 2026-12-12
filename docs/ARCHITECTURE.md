# Soral — Architecture

**Status:** HTTP Acquisition and all four implementation tasks are completed and approved under D-013, D-014, D-016 and D-017. Information and Evidence Storage and all five D-018 tasks are completed and approved at validated checkpoint `df2c013`.
**Last updated:** 2026-12-12
**Scope:** HTTP acquisition, evidence storage, and analysis of web content and resources.

## 1. Purpose and limits

Soral is designed as a CLI for active HTTP/HTTPS reconnaissance. The current implementation includes the approved offline foundation (`af26914`) and individual and batch HTTP acquisition.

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
  └── Application use cases (single URL via fetch)
         ├── URL & network policy
         ├── HTTP transport adapter (PycURL/libcurl, D-016)
         ├── Response classification
         ├── Evidence persistence (JSON + bytes + SHA-256)
         └── Static inventory and analysis (stdlib HTMLParser initially)
```

Separate the HTTP client from use cases so business logic **does not depend** on PycURL constants/callbacks. A transport result carries acquisition information, completion status, and associated errors independently of presentation. D-014 defines what to collect. D-017 approves the [initial contract](#contract-and-responsibilities).

### Dependencies

- **Python 3.11+**: typing, CLI with `argparse`, TOML config with `tomllib`, JSON/CSV, hashing, and tests with `unittest` (or `pytest` only as a development dependency if justified).
- **PycURL + libcurl**: approved HTTP transport under D-016. Batch acquisition uses bounded workers and a single completion consumer.
- **Initial HTML parsing**: standard library `html.parser`. If a corpus demonstrates limitations that affect results, separately propose another library; do not add it in advance.

Support for HTTP/2, HTTP/3, DoH, and certain TLS features depends on the actual libcurl build. The CLI must expose its versions/capabilities through `soral version` (and record them in evidence), without assuming absent features exist.

## 3. HTTP acquisition

[D-013](DECISIONS.md#d-013--http-connection-policies) governs redirects, private and local destinations, TLS verification, and explicit overrides. [D-014](DECISIONS.md#d-014--http-acquisition-requirements) defines supported methods, transfer limits, acquisition information, request identification, implicit network behavior, and the validation sequence.

Network policy applies to the effective destination and every redirect. Transport enforces limits during transfer, including when `Content-Length` is absent or inaccurate, and preserves received information with its completion status. The [feasibility findings](PYCURL-FEASIBILITY.md) apply to the tested build and fixtures. D-016 approves the transport choice.

### Contract and responsibilities

The owner approved D-017. The following names describe data and responsibilities. They impose no package layout.

| Boundary | Responsibility and data |
| --- | --- |
| CLI and configuration | Reuse `cli.py`, `config.py` and the existing version. Resolve D-013/D-014 settings for one invocation. Keep offline commands usable independently of the native transport. |
| Request | `original_url`, `method`, ordered `headers`, `user_agent`, and `settings` covering connection and transfer seconds, body and header byte limits, redirect mode and maximum, private access and certificate verification. Keep display preferences separate. |
| Acquisition | Own the overall outcome, UTC start timestamp, elapsed time, ordered redirect decisions, remaining budgets and interruption reason. The network policy owns admission. Require an allowed effective destination before every connection, including each redirect. A peer observation after connection cannot establish prior authorization. |
| Transport | Confine PycURL types, constants and exceptions to the adapter. Report observations and partial data in plain Python values. Retain the cause of a deliberate limit stop independently of the library error. |
| Exchange | Requested and effective URLs, actual method and sent headers when observed, remote IP, HTTP version, status, ordered response header blocks, body bytes, counts, TLS and timings. Use lists of name/value pairs to preserve duplicate headers. Distinguish configured from observed headers. |
| Redirect history | For each redirect record the source, HTTP status, proposed destination, decision and reason. A declined or blocked destination has no fabricated response. Keep the last observed response separate from the decision about the next destination. |
| Result | Reuse the foundation's target and error concepts. Include `outcome`, `response`, `redirects`, `started_at`, `elapsed_ms` and optional `error` with stable `code`, safe `message`, `phase` and optional hop index. Use interruption reasons such as timeout, premature close, body limit or header limit. |
| Presentation | Render a redacted view from the result. Reuse the existing sanitizer and JSON formatting where applicable. Keep policy, presentation and transport independent. Defer the H08 split until justified by growth. |

TLS fields cover verification state, protocol, cipher and certificate summaries when available. Record connection, TLS completion, first byte and total time as cumulative milliseconds from the start of each exchange. Use UTC timestamps with an explicit offset. Represent missing observations as `null` with a reason in `missing` keyed by JSON Pointer path (`unsupported`, `unavailable`, `not_applicable` or `redacted`). Zero and empty values denote observations.

### Accounting and outcomes

- Report `transferred_bytes` for known encoded payload bytes excluding headers and framing, `decoded_bytes` for bytes delivered after content decoding, and `retained_bytes` for the actual bytes kept. Count delivered bytes independently and derive retained length from the retained data. Use null for an unreliable transferred count. The observed 31-byte prefix with a zero download counter illustrates the distinction.
- Use one transfer deadline and cumulative decoded body and header budgets across the chain, with connection time bounded by the remaining deadline and the connection limit. Exclude human prompt time from the transfer budget. Include status lines, delimiters, interim blocks and trailers in header accounting. Separate retained whole header lines from the amount encountered. Keep the reason for any cutoff. D-014 defaults remain provisional.
- A fully received response is `complete` (0), including 404, 500, HEAD without a body and an intentionally unfollowed redirect. An interrupted acquisition with usable response headers or body is `partial` (3). This includes an ordinary transport interruption after a usable response from an earlier hop. Operational failure before any usable response or a security rejection is `failed` (1). For a prohibited next hop, preserve earlier observations and give rejection precedence. Use code 1 for an exhausted redirect limit with a requested continuation. Invalid arguments or configuration use 2 before acquisition.

### Output and privacy

Use a distinct `kind` of `http_acquisition` with string `schema_version` of `1`. Leave the offline schema intact. JSON contains one result document for a single URL. Batch JSON streams an array of the same result objects. JSONL emits and flushes one object per completed acquisition. Allow additive optional fields and version incompatible changes. Validate with fixtures before freezing the contract.

Omit body data by default. With `--body`, JSON and JSONL carry the retained bytes as Base64 with an encoding label, retained length and completeness flag. An empty complete body has length zero. For terminal text, keep LF line breaks, normalize CRLF to LF, and escape other controls. Display non-UTF-8 or NUL-containing bodies as Base64. Base64 preserves bytes and provides no confidentiality.

Use a safe metadata allowlist for all output including verbose diagnostics. Mask credentials, cookie values, custom secret headers and sensitive URL components before formatting. Explicit `--body` discloses the retained body bytes, which may contain secrets. Show ordinary URL paths. Omit user information, the entire query and the fragment, and mask path parameters and values associated with recognized credential or token labels. Keep header names, order and duplicates. Allow values for standard descriptive and protocol headers such as Host, User-Agent, Accept, Content-Type, Server, and Date. Mask authentication and cookie values and all unlisted values, including custom headers. Apply the same URL rule to redirect prompts. Redaction cannot identify every secret embedded in otherwise ordinary paths or header values. Structured errors use fixed messages. Machine-readable output includes the redacted metadata regardless of `--verbose`; that flag extends the text view. Text uses Request, Response, and Transfer sections. Timings display two decimal places in text and retain numeric precision in JSON and JSONL, and certificate fingerprints appear on separate text lines.

Treat a single-target session as interactive for D-013 when stdin and stderr are terminals. Input-file and multi-URL invocations never prompt. Prompt on stderr. Determine color separately for each stream, respect `NO_COLOR` and keep machine output undecorated. A missing terminal implies non-interactive behavior. See D-014 for the approved output rules.

### Downloads and types

Do not assume `Content-Type` faithfully represents the bytes. Record the declared value and, if useful, a limited content classification without treating it as absolute proof. Distinguish `timeout`, `dns_error`, `tls_error`, `connection_error`, `blocked_by_policy`, `http_response`, `size_limit`, `parse_error`, and `unsupported_content`. HTTP 403 means **access denied for that request**, not that the domain was removed.

## 4. Analysis and inventory

Analysis works from acquired content and, when available, saved evidence. Experimentation and Calibration evaluates these results using controlled and real-world cases. D-018 defines the evidence format. Analysis scope remains pending.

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

The CLI separates presentation from the information collected internally. The approved summary, `--verbose`, `--body`, JSON and JSONL output, Unix stream rules, and exit codes are defined in [D-014](DECISIONS.md#d-014--http-acquisition-requirements). D-017 selects `soral fetch` for individual and batch acquisition and approves the acquisition output schema. Task 1 accepts request settings and validates presentation against injected synthetic results. Task 2 uses the same result contract for real requests. Native transport loads only for `fetch`. An unavailable or incompatible build returns `transport_unavailable` with exit code 1.

### Task 2 transport decisions

- Restrict acquisition to HTTP/1.1 with fresh connections. Resolve and authorize the destination before each hop, including redirects. Reject an answer set containing a disallowed address. Select the first authorized address and pin it without automatic failover. A socket callback refuses any IP or port outside the selected endpoint. A pre-request callback verifies the connected IP and port before HTTP headers can be sent. Disable inherited proxies, libcurl redirects, credential-file lookup and connection reuse.
- Block private or local destinations by default. `--allow-private` does not allow scoped IPv6, unspecified, multicast, broadcast or recognized IPv6 transition/translation addresses. Evaluate IPv4-mapped addresses using the embedded IPv4 address. Reject ambiguous numeric authorities and user information in URLs.
- Preserve the method on supported redirects. Strip custom headers and restore the default User-Agent on an origin change. Reject user headers that control the authority, proxy or HTTP framing. The configured NSS resolver handles hostnames. A deadline bounds how long acquisition waits for it, but an outstanding resolver call may finish after the deadline. Late results never initiate an HTTP connection.
- Measure delivered decoded bytes in the body callback and derive retained length from the retained bytes. On incomplete responses, report encoded transferred bytes as unknown. On complete identity responses, use the independently measured body size. On complete compressed responses, use the encoded payload count if available. Charge body and header bytes across every hop. Header accounting uses the lines delivered by libcurl and charges the terminating CRLF of a completed nonempty trailer block when the callback omits it. It does not report raw wire size for headers that libcurl unfolds. Keep the final or last usable exchange. The redirect list records decisions about prior responses.
- Report observed timings and TLS verification state. Certificate fingerprints depend on backend certificate metadata. Report protocol and cipher details as unsupported for the initial adapter. No contract field requires PycURL objects. Task 3 checked production acquisition over HTTP/1.1 on Fedora with PycURL 7.49.1, libcurl 8.24.0 and OpenSSL 3.5.10. Windows acquisition fails closed because the pre-connection socket hook is documented for Unix. HTTP/2 and HTTP/3 remain disabled. The validated build does not establish a minimum supported build or validate macOS.

Keep the active request notice specified in D-005 separate from the security warning required by D-013. The notice is `Soral makes real HTTP requests; servers may log your activity.` and can be disabled with `soral config set warning false`. Offline commands do not display a network notice or create connections.

### Task 4 batch scheduling

One positional URL without `--input` uses the single-target path. Batch text displays the redacted original URL before each result and separates consecutive results with a divider. Otherwise, process positional URLs first, then sources in option order. Read one nonblank URL per line and retain duplicates. The configurable thread pool starts at most five acquisitions by default, with one input target allowed to wait ahead. A single writer consumes results in completion order and flushes each JSONL record. Workers use the existing acquisition path with separate handles, budgets and results. Outstanding native resolver calls also have a separate limit equal to the configured concurrency, and an expired resolver call holds its slot until it returns.

On Ctrl+C, stop scheduling and use cooperative cancellation during resolution and native transfer. Emit results already available and cancellation results for active targets, preserving partial responses. Close the JSON array before returning exit 130. Native callbacks determine cancellation latency when a transfer is idle. Late resolver answers are ignored. When a streaming input error occurs, reject further input, emit work already started, and return exit 2.

## 6. Information and Evidence Storage (D-018)

The owner approved D-018 after the final independent acceptance review of `df2c013`. Saving extends the selected-response contract with references to ordered exchanges, per-hop availability, request context and producer versions before presentation. See the [storage contract and implementation plan](EVIDENCE-STORAGE.md). Keep the selected exchange and D-017 outcome intact. A blocked destination has no invented response.

Explicit `--save DIRECTORY` preserves all available acquired metadata unredacted and exact retained decoded bytes, including prefixes. Private evidence may contain credentials, cookies, tokens, personal information and other sensitive content. Emit a brief stderr privacy warning. Apply existing redaction and terminal safety to ordinary presentation and diagnostics.

One writer publishes independent immutable records under generated IDs, grouped by run ID. Each contains an `http_evidence` version "1" manifest, its SHA-256 digest and any binary bodies with individual sizes and hashes. Private staging and Linux `renameat2(RENAME_NOREPLACE)` provide exclusive publication. File and directory synchronization precede acknowledgment. An unfinished stage is distinguishable from a published record. Integrity cannot establish authenticity.

Enforce a 4 MiB manifest limit and 1 GiB invocation budget configurable through `--max-save-bytes`. On exhaustion stop scheduling, let active acquisitions finish, save only results that fit and preserve prior records. Report unsaved results and the stop reason separately from acquisition outcomes. Never emit results for unprocessed input.

Offline listing uses compact redacted blocks. Showing and verifying evidence require no transport. Both body presentation and internal consumers receive the exact verified bytes through a read-only handle to a bounded buffer or a private snapshot. The reader caps temporary snapshots independently of manifest metadata. The default is 1 GiB per read operation and `show --max-read-bytes` can override it. Incremental verification can check larger artifacts without a snapshot. See the plan for layout, formats, safety, errors and acceptance tests.

## 7. Tests and design criteria

Use automated regression tests, functional checks through the normal entry points, and exploratory checks of meaningful edge cases. Choose scenarios in proportion to scope, complexity and risk. Record what ran, what source inspection supports, and what coverage remains unverified.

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
