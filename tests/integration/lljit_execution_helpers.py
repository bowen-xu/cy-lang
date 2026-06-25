import re
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from cyc.lljit_loader import load_lljit
from cyc.support import link_support_into_module


@dataclass(frozen=True)
class InProcessRunResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


def _run_with_c_stdout_capture(fn) -> tuple[int, str]:
    read_fd, write_fd = os.pipe()
    saved_stdout = os.dup(1)
    try:
        os.dup2(write_fd, 1)
        os.close(write_fd)
        returncode = int(fn())
        os.dup2(saved_stdout, 1)
        os.close(saved_stdout)
        saved_stdout = -1
        with os.fdopen(read_fd, "rb") as reader:
            output = reader.read().decode("utf-8", errors="replace")
            read_fd = -1
        return returncode, output
    finally:
        if saved_stdout != -1:
            os.dup2(saved_stdout, 1)
            os.close(saved_stdout)
        for fd in (read_fd, write_fd):
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass


def run_linked_main_value(
    ir: str,
    *,
    entry_symbol: str = "cy_test_main",
    module_name: str = "integration_value",
    opt_level: int = 0,
) -> int:
    """Run a Cy IR main through the in-process LLJIT backend and return i64.

    Older integration tests used a tiny native executable runner to print the
    full i64 return value. The LLJIT backend can call a renamed entrypoint
    directly, which keeps these tests aligned with the no external linker
    policy while preserving full-width return values.
    """

    linked = link_support_into_module(ir, opt_level=opt_level)
    if entry_symbol != "main":
        linked = re.sub(
            r'define\s+i64\s+@(?:"main"|main)\(',
            f'define i64 @"{entry_symbol}"(',
            linked,
            count=1,
        )
    lljit = load_lljit()
    return lljit.run_ir(
        linked,
        opt_level=opt_level,
        module_name=module_name,
        entry_symbol=entry_symbol,
        require_eh="__cy_personality_v0" in linked,
    )


def run_linked_main_result(
    ir: str,
    *,
    module_name: str = "integration_main",
    opt_level: int = 0,
) -> InProcessRunResult:
    returncode, stdout = _run_with_c_stdout_capture(
        lambda: run_linked_main(ir, module_name=module_name, opt_level=opt_level)
    )
    # Match subprocess returncode semantics used by legacy tests that executed
    # a temporary native binary: only the low 8 bits of main's integer result
    # are observable as a process exit status.
    return InProcessRunResult(returncode=returncode % 256, stdout=stdout)


def run_linked_main_result_isolated(
    ir: str,
    *,
    module_name: str = "integration_main",
    opt_level: int = 0,
) -> InProcessRunResult:
    """Run a linked main in a Python child process without building an executable.

    Use this only for tests that intentionally exercise abort/trap behavior.
    The backend still runs through LLJIT in-process in the child; the child
    process simply preserves the old subprocess-returncode observation model.
    """

    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as tmpdir:
        ir_path = Path(tmpdir) / "module.ll"
        ir_path.write_text(ir, encoding="utf-8")
        script = (
            "import sys\n"
            "from pathlib import Path\n"
            "from tests.integration.lljit_execution_helpers import run_linked_main\n"
            "ir = Path(sys.argv[1]).read_text(encoding='utf-8')\n"
            "value = run_linked_main(ir, module_name=sys.argv[2], opt_level=int(sys.argv[3]))\n"
            "raise SystemExit(value % 256)\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", script, str(ir_path), module_name, str(int(opt_level))],
            cwd=root,
            text=True,
            capture_output=True,
        )
    return InProcessRunResult(
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def run_linked_main(ir: str, *, module_name: str = "integration_main", opt_level: int = 0) -> int:
    return run_linked_main_value(
        ir,
        entry_symbol="main",
        module_name=module_name,
        opt_level=opt_level,
    )
