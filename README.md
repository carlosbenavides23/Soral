# Soral

Soral is an experimental Python CLI for single-URL HTTP acquisition. The `fetch` command sends real HTTP requests. The `version` and `config` commands run offline and can run without a working native transport.

Requires Python 3.11 or later. Install locally with `python -m pip install -e .`. Run `soral --help`, `soral --version`, `soral version --format json`, or `soral config show --format json`. `soral config set warning false` disables the real-request notice from `fetch`. Security warnings still go to stderr. `SORAL_CONFIG_HOME` overrides the configuration base directory, followed by `XDG_CONFIG_HOME`, then `~/.config`; the file is `soral/config.toml` under that base. Only the boolean `warning` is supported. Configuration is limited to 16 KiB of UTF-8 TOML. Reads and writes reject symbolic links at the file and its immediate parent directory. Updates replace the file atomically. Use a trusted configuration directory because these checks do not guard against concurrent path changes, and concurrent writers can overwrite one another.

`version` and `config show` accept `text`, `json`, and `jsonl`; the latter emits one JSON object on one line. Data goes to stdout and diagnostics to stderr. Following D-014, exit code `0` indicates success, `1` an operational failure or security policy rejection (such as a rejected symlink), and `2` invalid arguments or configuration. Code `3` indicates a partial acquisition. The offline target result contract retains schema version `1`, target, and optional typed error. Run tests with `python -m unittest discover -s tests`.

## Single-URL command

Run `soral fetch --help` for the options. `soral fetch URL --format jsonl` writes one result to stdout. An unavailable or incompatible PycURL/libcurl build produces a structured `transport_unavailable` result with exit code 1. Timeouts are specified in seconds and size limits in bytes. HTTP acquisition results use `kind: "http_acquisition"` and schema version `"1"`. The `--body` option explicitly discloses retained body bytes when available.

The offline foundation is approved at `af26914`. The [development roadmap](docs/ROADMAP.md) records the status of HTTP Acquisition. Task 1 is approved and Task 2 is awaiting review. The transport currently uses HTTP/1.1. Windows acquisition is unavailable because the PycURL socket check used here is documented for Unix. Other builds and platforms still require validation.
