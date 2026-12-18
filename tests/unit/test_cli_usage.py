"""How the command line answers a request for help, an option nobody knows, and a missing file."""

from __future__ import annotations

import inspect
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Final, NamedTuple
from unittest import mock

from cyc import main as cli
from cyc import main_options
from cyc.main_options import usage_text

__all__: list[str] = ["CommandLineTests", "UsageTextTests"]

# In the parser an option is a string literal; in the usage it stands on its own.
_PARSED_OPTION: Final[re.Pattern[str]] = re.compile(r'"(--[a-z][a-z-]*)')
_LISTED_OPTION: Final[re.Pattern[str]] = re.compile(r"(?<![\w-])(--[a-z][a-z-]*)")
_HELP_REQUESTS: Final[tuple[tuple[str, ...], ...]] = (
    ("--help",),
    ("-h",),
    ("help",),
    ("run", "--help"),
    ("build", "-h"),
    ("ir", "--help"),
    ("cache", "--help"),
)


class CommandLineTests(unittest.TestCase):
    def test_asking_for_help_prints_the_usage_and_succeeds(self) -> None:
        for arguments in _HELP_REQUESTS:
            with self.subTest(arguments):
                code, out, err = _invoke(*arguments)

                self.assertEqual(code, 0)
                self.assertEqual(out, usage_text() + "\n")
                self.assertEqual(err, "")

    def test_no_command_prints_the_usage_and_fails(self) -> None:
        code, out, _err = _invoke()

        self.assertEqual(code, 1)
        self.assertEqual(out, usage_text() + "\n")

    def test_an_option_nobody_knows_is_a_usage_error(self) -> None:
        # Left in place of the input file, it must not be opened as one.
        code, out, err = _invoke("build", "--forc-build")

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertEqual(err.splitlines()[0], "unknown option: --forc-build")
        self.assertIn("Usage:", err)

    def test_an_option_without_its_value_is_a_usage_error(self) -> None:
        code, _out, err = _invoke("run", "--output", "x", "main.cy")

        self.assertEqual(code, 1)
        self.assertEqual(err.splitlines()[0], "run expects exactly one input file")

    def test_a_command_without_its_input_file_is_a_usage_error(self) -> None:
        for command in ("run", "build", "ir"):
            with self.subTest(command):
                code, _out, err = _invoke(command)

                self.assertEqual(code, 1)
                self.assertEqual(
                    err.splitlines()[0], f"{command} expects exactly one input file"
                )
                self.assertIn("Usage:", err)

    def test_an_input_file_that_cannot_be_read_is_a_diagnostic(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = str(Path(tmpdir) / "missing.cy")
            report = Path(tmpdir) / "report.json"
            for command in ("run", "build", "ir"):
                with self.subTest(command):
                    code, out, err = _invoke(
                        command, missing, "--diagnostics-json", str(report)
                    )

                    self.assertEqual(code, 1)
                    self.assertEqual(out, "")
                    self.assertEqual(
                        err.splitlines()[0],
                        f"cannot read input file {missing}: No such file or directory",
                    )
                    self.assertIn("cannot read input file", report.read_text("utf-8"))

    def test_a_directory_is_not_an_input_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            code, _out, err = _invoke("build", tmpdir)

        self.assertEqual(code, 1)
        self.assertTrue(err.startswith(f"cannot read input file {tmpdir}: "), err)


class UsageTextTests(unittest.TestCase):
    def test_every_option_the_parser_accepts_is_listed(self) -> None:
        # The usage was kept in two places and neither listed every option. A test keeps
        # the one that is left complete.
        parser_source = inspect.getsource(main_options._parse_common_args)
        accepted = set(_PARSED_OPTION.findall(parser_source))
        listed = set(_LISTED_OPTION.findall(usage_text()))

        self.assertGreater(len(accepted), 10)
        self.assertEqual(sorted(accepted - listed), [])


class _Invocation(NamedTuple):
    """What one command-line invocation returned and printed."""

    code: int
    out: str
    err: str


def _invoke(*arguments: str) -> _Invocation:
    """Run the command line with ``arguments`` and return its exit code and its streams."""

    out, err = io.StringIO(), io.StringIO()
    code = 0
    with (
        mock.patch.object(sys, "argv", ["cyc.main", *arguments]),
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        try:
            cli.main()
        except SystemExit as exit:
            code = exit.code if isinstance(exit.code, int) else 1
    return _Invocation(code=code, out=out.getvalue(), err=err.getvalue())


if __name__ == "__main__":
    unittest.main()
