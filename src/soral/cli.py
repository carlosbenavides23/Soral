import argparse
import sys
from . import __version__
from .config import config_path, load, save
from .contracts import render, sanitize
from .fetch_cli import Acquire, FetchArgumentError, add_fetch_arguments, run_fetch

class SoralArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse includes argument values in some errors, including custom headers.
        if getattr(self, "hide_argument_values", False):
            message = "invalid fetch arguments (see soral fetch --help)"
        super().error(sanitize(message))


def main(argv=None, *, acquire: Acquire | None = None):
    argv = sys.argv[1:] if argv is None else argv
    parser = SoralArgumentParser(prog="soral", description="Experimental HTTP acquisition and static inventory CLI.")
    parser.hide_argument_values = bool(argv and argv[0] == "fetch")
    parser.add_argument("--version", action="version", version=f"soral {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    version = sub.add_parser("version", help="show version")
    version.add_argument("--format", choices=("text", "json", "jsonl"), default="text")
    config = sub.add_parser("config", help="manage local configuration")
    actions = config.add_subparsers(dest="action", required=True)
    show = actions.add_parser("show")
    show.add_argument("--format", choices=("text", "json", "jsonl"), default="text")
    set_parser = actions.add_parser("set")
    set_parser.add_argument("key", choices=("warning",))
    set_parser.add_argument("value", choices=("true", "false"))
    fetch = sub.add_parser(
        "fetch", help="prepare a single HTTP acquisition (transport unavailable)", allow_abbrev=False,
    )
    fetch.hide_argument_values = True
    # argparse gained its color attribute in Python 3.14. Keep fetch help and
    # diagnostics plain so forced color cannot decorate a pipe.
    if hasattr(fetch, "color"):
        fetch.color = False
        if parser.hide_argument_values:
            parser.color = False
    add_fetch_arguments(fetch)
    args, unknown = parser.parse_known_args(argv)
    if unknown:
        if args.command == "fetch":
            fetch.error("unrecognized arguments")
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")
    if args.command == "fetch":
        try:
            return run_fetch(args, acquire)
        except FetchArgumentError as exc:
            print(f"soral fetch: {exc}", file=sys.stderr)
            return 2
    try:
        if args.command == "version":
            data = {"version": __version__, "schema_version": "1"}
            print(f"soral {__version__}" if args.format == "text" else render(data, args.format))
        elif args.action == "show":
            data = load(config_path())
            print(f"warning = {str(data['warning']).lower()}" if args.format == "text" else render(data, args.format))
        else:
            path = config_path()
            data = load(path)
            data[args.key] = args.value == "true"
            save(path, data)
    except ValueError as exc:
        print(f"soral: {sanitize(str(exc))}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"soral: {sanitize(str(exc))}", file=sys.stderr)
        return 1
    return 0
