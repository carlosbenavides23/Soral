# Soral

Soral is an experimental Python CLI for individual and batch HTTP acquisition. The `fetch` command sends real HTTP requests. The `version`, `config` and `evidence` commands run offline and can run without a working native transport.

Requires Python 3.11 or later. Install locally with `python -m pip install -e .`. Run `soral --help`, `soral --version`, `soral version --format json`, or `soral config show --format json`. `soral config set warning false` disables the real-request notice from `fetch`. Security warnings still go to stderr. `SORAL_CONFIG_HOME` overrides the configuration base directory, followed by `XDG_CONFIG_HOME`, then `~/.config`; the file is `soral/config.toml` under that base. Only the boolean `warning` is supported. Configuration is limited to 16 KiB of UTF-8 TOML. Reads and writes reject symbolic links at the file and its immediate parent directory. Updates replace the file atomically. Use a trusted configuration directory because these checks do not guard against concurrent path changes, and concurrent writers can overwrite one another.

`version` and `config show` accept `text`, `json`, and `jsonl`; the latter emits one JSON object on one line. Data goes to stdout and diagnostics to stderr. Following D-014, exit code `0` indicates success, `1` an operational failure or security policy rejection (such as a rejected symlink), and `2` invalid arguments or configuration. Code `3` indicates a partial acquisition. The offline target result contract retains schema version `1`, target, and optional typed error. Run tests with `python -m unittest discover -s tests`.

## Acquisition command

Run `soral fetch --help` for the options. `soral fetch URL --format jsonl` writes one result to stdout. An unavailable or incompatible PycURL/libcurl build produces a structured `transport_unavailable` result with exit code 1. Timeouts are specified in seconds and size limits in bytes. HTTP acquisition results use `kind: "http_acquisition"` and schema version `"1"`. The default text summary groups request, response, and transfer details. `--verbose` adds headers, redirect details, and timings. Output retains ordinary URL paths and an allowlist of standard header values. Redaction cannot identify secrets in arbitrary path segments or otherwise ordinary header values. `--body` explicitly discloses retained body bytes when available.

For a batch, give multiple positional URLs or use `--input FILE` or `--input -`. Input files are UTF-8. Supply one URL per line. You can repeat `--input` to read more files. Blank lines are ignored and duplicates are kept. Batch mode uses up to five simultaneous acquisitions by default. Set `--concurrency N` to change the limit. Redirects in a batch require `--follow`.

Results arrive in completion order. Batch text starts each result with the redacted original URL and separates consecutive results with a divider. Batch JSON is an array and JSONL emits and flushes one record per result. Ctrl+C stops queued work and preserves completed results and any partial data returned by active transfers. Batch exit codes are 0 for all complete, 1 for all failed, 2 for invalid input or configuration, 3 for any partial result or mixed outcomes, and 130 for interruption. A malformed line discovered during streaming returns 2 after the already-started acquisitions report their results.

The offline foundation is approved at `af26914`. The [development roadmap](docs/ROADMAP.md) records the status of HTTP Acquisition. HTTP Acquisition and all four tasks are completed and approved. The owner approved [D-018 Information and Evidence Storage](docs/EVIDENCE-STORAGE.md) and all five tasks at validated checkpoint `df2c013`. The Linux validation used HTTP/1.1. Windows acquisition returns `transport_unavailable`. HTTP/2 and HTTP/3 are disabled, and TLS protocol and cipher fields are reported as unsupported. See the [validation record](docs/PROGRESS.md#http-acquisition-task-3-delivered-for-review) for the tested build and limitations.

## Save and inspect evidence

```sh
soral fetch https://example.invalid/ --save "$HOME/soral-evidence" --format json
soral evidence list "$HOME/soral-evidence"
soral evidence show "$HOME/soral-evidence" EVIDENCE_ID --hop 0 --body
soral evidence verify "$HOME/soral-evidence" --format jsonl
```

Saving is opt-in. Each completed acquisition result can have its own record and receipt, including failures, redirect exchanges and interrupted transfers. A save receipt reports the storage result separately from the acquisition outcome. Ordinary reports stay redacted. Saved metadata and bodies may contain credentials, cookies, tokens and personal information. Choose a private location outside tracked source trees. Offline body display is explicit and uses the verified retained bytes.

Saving defaults to a 1 GiB invocation budget. Override it with `--max-save-bytes BYTES`. Each manifest has a 4 MiB limit. Budget exhaustion stops new batch work, allows active acquisitions to finish and reports which results could be saved. A zero budget starts no acquisitions. Acquisition transfer limits still apply independently.

Evidence storage is Linux-first and uses an owned local root with mode `0700` under an existing trusted parent. Directory components must be free of symlinks. Saving requires support for exclusive publication and directory synchronization. Bodies larger than 64 KiB use a private verified snapshot. `evidence show --max-read-bytes BYTES` sets the temporary snapshot ceiling per read operation and defaults to 1 GiB. A larger artifact is refused before body display. `evidence verify` can check larger artifacts incrementally without a snapshot. Verification checks integrity through sizes and SHA-256. See the [storage plan](docs/EVIDENCE-STORAGE.md) for the filesystem model, output and exit semantics.
