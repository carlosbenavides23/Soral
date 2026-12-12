import argparse
import sys
from . import __version__
from .config import config_path, load, save
from .contracts import render, sanitize
from .evidence_cli import add_evidence_arguments, run_evidence
from .fetch_cli import Acquire, FetchArgumentError, add_fetch_arguments, run_fetch

class SoralArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse includes argument values in some errors, including custom headers.
        if getattr(self, "hide_argument_values", False):
            message = getattr(self, "safe_argument_error", "invalid fetch arguments (see soral fetch --help)")
        super().error(sanitize(message))


def main(argv=None, *, acquire: Acquire | None = None):
    argv = sys.argv[1:] if argv is None else argv
    parser = SoralArgumentParser(prog="soral", description="Experimental HTTP acquisition and static inventory CLI.")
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
        "fetch", help="acquire one or more HTTP URLs", allow_abbrev=False,
    )
    fetch.hide_argument_values = True
    # argparse gained its color attribute in Python 3.14. Keep fetch help and
    # diagnostics plain so forced color cannot decorate a pipe.
    if hasattr(fetch, "color"):
        fetch.color = False
    add_fetch_arguments(fetch)
    evidence = sub.add_parser("evidence", help="list, show or verify local evidence", allow_abbrev=False)
    evidence.hide_argument_values = True
    evidence.safe_argument_error = "invalid evidence arguments (see soral evidence --help)"
    add_evidence_arguments(evidence)
    if argv and argv[0] == "fetch":
        args, unknown = fetch.parse_known_intermixed_args(argv[1:])
        args.command = "fetch"
    else:
        args, unknown = parser.parse_known_args(argv)
    if unknown:
        if args.command == "fetch":
            fetch.error("unrecognized arguments")
        if args.command == "evidence":
            evidence.error("invalid evidence arguments (see soral evidence --help)")
        parser.error(f"unrecognized arguments: {' '.join(unknown)}")
    if args.command == "fetch":
        try:
            return run_fetch(args, acquire)
        except FetchArgumentError as exc:
            print(f"soral fetch: {exc}", file=sys.stderr)
            return 2
    if args.command == "evidence":
        return run_evidence(args)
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
