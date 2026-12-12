# PycURL feasibility review

2026-12-12 · Fedora Linux 45 Workstation · CPython 3.15.2 · PycURL 7.49.1 · libcurl 8.24.0 · OpenSSL 3.5.10

**Recommendation — Supported with limitations.** Retain PycURL as the preferred candidate for D-014 on this build. The controlled cases demonstrate the essential primitives for destination control and partial retention. The results depend on application policy and accounting. They do not establish a security guarantee for arbitrary destinations or authorize implementation.

## Local evidence

The [isolated fixture](../experiments/loopback_isolation.py) ran in a new Linux network namespace containing only loopback. Kernel route lookups for the documentation addresses `192.0.2.1` and `2001:db8::1` returned network unreachable. These were route queries without outbound traffic. The Python process, local servers, and native libcurl shared this network namespace. HTTP returned 204 on both `127.0.0.1` and `::1`. HTTPS on IPv4 rejected a self-signed certificate with error 60, then returned 204 with explicit trust in the temporary certificate.

## Follow-up experiments

The [additional cases](../experiments/loopback_limits.py) used the same environment and fresh loopback-only namespaces. Small test thresholds exercised the limits without changing D-014 defaults. The original isolation and trust checks were retained without rerunning them.

| Capability | Classification | Observed result |
| --- | --- | --- |
| Address pinning and peer verification | Validated for fresh IPv4 connections | Localhost resolved to a set including 127.0.0.1 and excluding 127.0.0.2. Both pinned requests connected to 127.0.0.2, confirmed by peer information and server counts. |
| Proxy exclusion | Validated for HTTP | An inherited local HTTP proxy received the positive control. It received zero additional connections during the pinned cases. |
| Redirect policy | Validated for the fixture | Two separately observed 302 responses. The relative first hop passed the fixture allowlist. The next destination failed the check before connection. The fixture supplied the decisions. CLI prompts and automatic mode remain outside this investigation. |
| Connection timeout | Validated during TLS setup | A stalled handshake stopped after 301 ms with a 300 ms connection limit, a 2.5 s overall limit, error 28 and no HTTP status. |
| Transfer timeout and interruption | Validated | A 350 ms transfer limit produced error 28 during a one-second pause. Premature close produced error 18. Both retained HTTP 404, 93 header bytes including duplicate fields and the exact first 13 body bytes. |
| Header limit | Validated for one response | A 160-byte budget retained 157 bytes of whole header lines, both duplicate fields and zero body bytes. The next line triggered error 23. |
| Body limit and gzip | Validated for decoded prefixes | Plain and gzip responses retained exactly 31 bytes of the 4096-byte original and stopped with error 23. The gzip payload was 43 bytes. Preserved headers measured 93 and 115 bytes respectively. |
| Complete response and metadata | Validated for HTTPS over HTTP/1.1 | A complete 404 succeeded with 4096 matching body bytes. Effective URL, GET, peer, HTTP version and downloaded size matched the fixture. |
| Outgoing request headers | Supported with limitations | The 244-byte request block matched the server's request line and reconstructed fields. The initial comparison failed because Python's email serializer folded the long User-Agent. Reconstructing from raw field items resolved the discrepancy. This checks the fixture's HTTP/1.1 formatting only. |
| Certificate and timings | Supported with limitations | One certificate entry. Connection, TLS completion, first byte and total elapsed times were 201, 4238, 5353 and 5491 microseconds in one run. These are cumulative observations. TLS protocol and cipher details remain unverified. |

### Consequences for D-014

- The downloaded size counter returned 13 after timeout and premature close, but **zero** on both body callback aborts despite 31 retained bytes. Error 23 also covered the header cutoff. The library result alone cannot identify the specific limit or retained length. Keep the distinction between received, decoded and retained bytes open in the contract.
- The same timeout error arose before and after an HTTP response. HTTP status alone also cannot distinguish complete and interrupted 404s. Original input, acquisition timestamp, policy history and completion reason require application context.
- The fixed mapping conflicts with local resolution. It exercises the address override without a changing DNS authority. The original IPv6 test verified basic connectivity only. IPv6 pinning, pooled connections, other proxy variables, cross-hop budgets and HTTP/2 or HTTP/3 header fidelity remain unverified. The namespace had only loopback, the servers closed each connection and the fixture spoke HTTP/1.1. No general destination policy or production client exists here.
- No observed limitation requires replacing PycURL. If stronger guarantees are required than these cases demonstrate, reassess the candidate before proceeding. Fine-grained accounting, sensitive field handling and minimum supported builds remain open.

### Documentation evidence

These sources explain scope beyond the experiments. libcurl documents [connection time within the total budget](https://curl.se/libcurl/c/CURLOPT_CONNECTTIMEOUT.html), [variable decompression behavior](https://curl.se/libcurl/c/CURLOPT_ACCEPT_ENCODING.html), [headers spanning multiple responses](https://curl.se/libcurl/c/CURLOPT_HEADERFUNCTION.html) and [backend-dependent certificate information](https://curl.se/libcurl/c/CURLINFO_CERTINFO.html). The [Linux namespace model](https://man7.org/linux/man-pages/man7/network_namespaces.7.html) explains the local IP isolation.

## Reproduction and portability

To reproduce the follow-up cases from the repository root on Fedora with Python, uv, OpenSSL, iproute and unshare available, create an isolated environment and run the fixture. Only dependency installation requires repository access.

```sh
work=$(mktemp -d)
uv venv --no-cache --python /usr/bin/python3 --offline "$work/env"
uv pip install --python "$work/env/bin/python" --no-cache --only-binary :all: pycurl==7.49.1
unshare -Urn sh -ec 'ip link set lo up; LC_ALL=C "$1" experiments/loopback_limits.py' sh "$work/env/bin/python"
```

The workspace sandbox denied netlink inspection. The experiment succeeded with permission to create and configure a separate namespace on Fedora. Where namespaces are unavailable, a disconnected VM with local fixtures is a possible alternative requiring separate verification. Windows remains untested. This Linux harness depends on Linux kernel facilities, and [PycURL installation](https://pycurl.github.io/docs/latest/install.html) requires compatible build and runtime TLS libraries. The observed versions establish one working combination. Minimum capabilities remain open.
