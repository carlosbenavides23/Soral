import contextlib, io, json, os, socket, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from soral import __version__
from soral.cli import main
from soral.config import MAX_CONFIG_BYTES, save
from soral.contracts import ResultError, TargetResult, render, sanitize

class CLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p = patch.dict(os.environ, {"SORAL_CONFIG_HOME": self.tmp.name}); p.start(); self.addCleanup(p.stop)
    def call(self, args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), patch.object(socket.socket, "connect", side_effect=AssertionError("network")):
            try: code = main(args)
            except SystemExit as exc: code = exc.code
        return code, out.getvalue(), err.getvalue()
    def test_help_version_invalid(self):
        for args in (["--help"], ["--version"]):
            code, out, err = self.call(args); self.assertEqual(code, 0); self.assertTrue(out); self.assertEqual(err, "")
        code, out, err = self.call(["scan", "https://example.invalid"])
        self.assertEqual(code, 2); self.assertEqual(out, ""); self.assertTrue(err)
    def test_config_formats(self):
        self.assertEqual(self.call(["config", "set", "warning", "false"]), (0, "", ""))
        for fmt in ("json", "jsonl"):
            code, out, err = self.call(["config", "show", "--format", fmt])
            self.assertEqual((code, err), (0, "")); self.assertEqual(json.loads(out), {"warning": False}); self.assertEqual(len(out.splitlines()), 1)
            self.assertEqual(json.loads(self.call(["version", "--format", fmt])[1])["schema_version"], "1")
    def test_invalid_config(self):
        path = Path(self.tmp.name) / "soral" / "config.toml"; path.parent.mkdir(); path.write_text("warning = [", encoding="utf-8")
        code, out, err = self.call(["config", "show"]); self.assertEqual(code, 2); self.assertEqual(out, ""); self.assertTrue(err)
        code, out, err = self.call(["config", "set", "warning", "maybe"]); self.assertEqual(code, 2); self.assertEqual(out, ""); self.assertTrue(err)
    def test_contract_controls(self):
        obj = TargetResult("example", ResultError("blocked", "no"))
        self.assertEqual(json.loads(render(obj, "json"))["error"]["code"], "blocked")
        self.assertNotIn("\x1b", sanitize("x\x1b[31m\n")); self.assertNotIn("\n", sanitize("x\n"))

    def test_argument_errors_escape_control_characters(self):
        bad = "bad\x1b\x07\nvalue"
        for args in (["version", bad], ["config", "set", "warning", bad]):
            with self.subTest(args=args):
                code, out, err = self.call(args)
                self.assertEqual((code, out), (2, ""))
                self.assertNotIn("\x1b", err)
                self.assertNotIn("\x07", err)
                self.assertIn(r"\x1b" if args[0] == "config" else r"\u001b", err)
                self.assertNotIn("\nvalue", err)

    def test_cli_version_formats_agree(self):
        self.assertEqual(self.call(["--version"]), (0, f"soral {__version__}\n", ""))
        code, out, err = self.call(["version", "--format", "json"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["version"], __version__)

    def test_config_size_boundary_and_invalid_encoding(self):
        path = Path(self.tmp.name) / "soral" / "config.toml"
        path.parent.mkdir()
        valid = b"warning = false\n"
        at_limit = valid + b" " * (MAX_CONFIG_BYTES - len(valid))
        path.write_bytes(at_limit)
        self.assertEqual(self.call(["config", "show"]), (0, "warning = false\n", ""))
        for raw, diagnostic in ((at_limit + b" ", "exceeds 16 KiB"), (b"\xff", "utf-8")):
            with self.subTest(diagnostic=diagnostic):
                path.write_bytes(raw)
                for args in (["config", "show"], ["config", "set", "warning", "true"]):
                    code, out, err = self.call(args)
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn(diagnostic, err)
                self.assertEqual(path.read_bytes(), raw)

    def test_config_rejects_symlink_for_reads_and_writes(self):
        root = Path(self.tmp.name)
        path = root / "soral" / "config.toml"
        target_dir = root / "target"
        target_dir.mkdir()
        target = target_dir / path.name
        target.write_text("warning = false\n", encoding="utf-8")
        for link_parent in (False, True):
            with self.subTest(link_parent=link_parent):
                try:
                    if link_parent:
                        path.parent.symlink_to(target_dir, target_is_directory=True)
                    else:
                        path.parent.mkdir()
                        path.symlink_to(target)
                except (NotImplementedError, OSError) as exc:
                    self.skipTest(f"symlinks unavailable: {exc}")
                for args in (["config", "show"], ["config", "set", "warning", "true"]):
                    code, out, err = self.call(args)
                    self.assertEqual((code, out), (1, ""))
                    self.assertIn("symlink", err)
                with self.assertRaises(PermissionError):
                    save(path, {"warning": True})
                self.assertEqual(target.read_text(encoding="utf-8"), "warning = false\n")
                if not link_parent:
                    path.unlink()
                    path.parent.rmdir()

    def test_operational_config_errors_exit_one(self):
        for operation, args in (
            ("load", ["config", "show"]),
            ("save", ["config", "set", "warning", "false"]),
        ):
            with self.subTest(operation=operation), patch(
                f"soral.cli.{operation}", side_effect=OSError("I/O failed")
            ):
                self.assertEqual(self.call(args), (1, "", "soral: I/O failed\n"))

if __name__ == "__main__": unittest.main()
