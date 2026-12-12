# PycURL feasibility review

2026-12-12 · Fedora Linux 45 Workstation · CPython 3.15.2 · PycURL 7.49.1 · libcurl 8.24.0 · OpenSSL 3.5.10

**Overall outcome — Inconclusive.** The Linux wheel passed local compatibility and certificate trust checks. D-014 still requires evidence for effective destination enforcement, redirect policy, limits, and interrupted responses. Retain PycURL as a candidate pending that evidence.

## Local evidence

The [isolated fixture](../experiments/loopback_isolation.py) ran in a new Linux network namespace containing only loopback. Kernel route lookups for the documentation addresses `192.0.2.1` and `2001:db8::1` returned network unreachable. These were route queries without outbound traffic. The Python process, local servers, and native libcurl shared this network namespace. HTTP returned 204 on both `127.0.0.1` and `::1`. HTTPS on IPv4 rejected a self-signed certificate with error 60, then returned 204 with explicit trust in the temporary certificate.

The fixture removes proxy variables for isolation. This run provides no evidence about how a production client would handle inherited proxies. The test uses numeric addresses, fresh local sockets, and empty response bodies. Its timeout is a safety bound.

## Capability assessment

Only rows marked validated report successful experiments. The remaining assessments describe documentation or gaps in evidence.

| Capability | Classification | Evidence or limitation |
| --- | --- | --- |
| Fedora wheel, loopback HTTP over IPv4 and IPv6, status code | Validated | Runtime version string and two 204 responses |
| HTTPS certificate trust on IPv4 | Validated | Rejection and explicit trust with the same certificate. [Certificate verification](https://curl.se/libcurl/c/CURLOPT_SSL_VERIFYPEER.html) |
| Local IP network isolation, including native code | Validated | Only loopback existed and neither address family had an external route. Scope is ordinary IP networking in the fresh namespace. [Linux network namespaces](https://man7.org/linux/man-pages/man7/network_namespaces.7.html) |
| Effective destination before connection, DNS changes, actual peer comparison, policy per hop, proxy independence | Inconclusive | Loopback success cannot establish these guarantees. libcurl recognizes [proxy environment variables](https://curl.se/libcurl/c/CURLOPT_PROXY.html). |
| Connection and transfer timeouts | Supported but not experimentally validated | The [connection phase](https://curl.se/libcurl/c/CURLOPT_CONNECTTIMEOUT.html) falls within the [overall timeout](https://curl.se/libcurl/c/CURLOPT_TIMEOUT.html). Chain accounting remains open. |
| Size limits and compressed responses | Supported with limitations | [Size enforcement](https://curl.se/libcurl/c/CURLOPT_MAXFILESIZE_LARGE.html) during automatic decompression depends on libcurl version. [Decoded bytes](https://curl.se/libcurl/c/CURLOPT_ACCEPT_ENCODING.html) can differ from the declared length. The aggregate header budget and exact cutoff behavior remain unverified. |
| Preservation on interruption and complete, partial or failed classification | Inconclusive | The fixture exercised complete empty responses and certificate rejection only. Partial retention and reason reporting remain unverified. |
| Individual redirect handling | Supported but not experimentally validated | [Redirect behavior](https://curl.se/libcurl/c/CURLOPT_FOLLOWLOCATION.html) allows application decisions. D-013 prompts, automatic mode, limits, and destination checks remain unverified. |
| Effective URL, remote IP, HTTP version, transfer sizes and timings | Supported but not experimentally validated | [Transfer metadata](https://curl.se/libcurl/c/curl_easy_getinfo.html) depends on the transfer phase reached. Binding availability and accuracy on interruption remain open. |
| Response headers, body and redirect history | Supported with limitations | [Header delivery](https://curl.se/libcurl/c/CURLOPT_HEADERFUNCTION.html) may span multiple responses. [Body delivery](https://curl.se/libcurl/c/CURLOPT_WRITEFUNCTION.html) can omit intermediate bodies during automatic redirects. Full history requires application bookkeeping. |
| Original URL, method, actual outbound headers, timestamp, completion and errors | Inconclusive | Input values and an application timestamp can supply context. Exact sent headers and the complete mapping from transfer outcomes to D-014 records remain unverified. |
| TLS and certificate metadata | Supported with limitations | [Certificate chain reporting](https://curl.se/libcurl/c/CURLINFO_CERTINFO.html) depends on the TLS backend. Trust checks alone establish neither field coverage nor portability. |

## Reproduction and portability

From the repository root on Fedora with Python, uv, OpenSSL, iproute and unshare available, create an isolated environment and run the fixture. Only dependency installation requires repository access.

```sh
work=$(mktemp -d)
uv venv --no-cache --python /usr/bin/python3 --offline "$work/env"
uv pip install --python "$work/env/bin/python" --no-cache --only-binary :all: pycurl==7.49.1
unshare -Urn sh -ec 'ip link set lo up; LC_ALL=C "$1" experiments/loopback_isolation.py' sh "$work/env/bin/python"
```

The workspace sandbox denied netlink inspection. The experiment succeeded with permission to create and configure a separate namespace on Fedora. Where namespaces are unavailable, a disconnected VM with local fixtures is a possible alternative requiring separate verification. Windows remains untested. This Linux harness depends on Linux kernel facilities, and [PycURL installation](https://pycurl.github.io/docs/latest/install.html) requires compatible build and runtime TLS libraries. The observed versions establish one working combination. Minimum capabilities remain open.

No material transport incompatibility was demonstrated. If a required security guarantee proves unavailable, pause selection and compare alternatives against the same requirements before changing D-004.
