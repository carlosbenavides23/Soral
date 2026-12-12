# Soral

Soral is an experimental Python CLI foundation for future active HTTP acquisition and static inventory. The current implementation is offline: it sends no HTTP requests, does not inspect websites, and does not execute JavaScript or classify phishing. The `fetch` command currently parses single-URL requests and presents acquisition results for offline validation.

Requires Python 3.11 or later. Install locally with `python -m pip install -e .`. Run `soral --help`, `soral --version`, `soral version --format json`, or `soral config show --format json`. `soral config set warning false` persists the setting for future active commands; no network warning is emitted in the current offline implementation. `SORAL_CONFIG_HOME` overrides the configuration base directory, followed by `XDG_CONFIG_HOME`, then `~/.config`; the file is `soral/config.toml` under that base. Only the boolean `warning` is supported. Configuration is limited to 16 KiB of UTF-8 TOML. Reads and writes reject symbolic links at the file and its immediate parent directory. Updates replace the file atomically. Use a trusted configuration directory because these checks do not guard against concurrent path changes, and concurrent writers can overwrite one another.

`version` and `config show` accept `text`, `json`, and `jsonl`; the latter emits one JSON object on one line. Data goes to stdout and diagnostics to stderr. Following D-014, exit code `0` indicates success, `1` an operational failure or security policy rejection (such as a rejected symlink), and `2` invalid arguments or configuration. Code `3` indicates a partial acquisition. The offline target result contract retains schema version `1`, target, and optional typed error. Run tests with `python -m unittest discover -s tests`.

## Single-URL command

Run `soral fetch --help` for options. For example, `soral fetch https://example.invalid/ --format jsonl` currently returns a structured `transport_unavailable` result and exits with code `1`. Timeouts are specified in seconds and size limits in bytes. HTTP acquisition results use `kind: "http_acquisition"` and schema version `"1"`. The `--body` option explicitly discloses retained body bytes when available.

The offline foundation is approved at `af26914`. The [development roadmap](docs/ROADMAP.md) records the status of HTTP Acquisition. The owner authorized Task 1 for the contracts, CLI and presentation.
