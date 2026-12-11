"""Verify exception cleanup for in-place replacement of local class fields and same-function known-owner ``ref`` values."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_lljit_and_native(
    test: unittest.TestCase,
    source: str,
    *,
    name: str,
    expected: int,
    expected_stderr: str = "",
    check_native: bool = False,
) -> None:
    """Verify return values and stderr under LLJIT (O0/O2) and optional native executables (O0/O2)."""

    _, ir = compile_source(source)
    for opt_level in (0, 2):
        result = run_linked_main_result_isolated(
            ir, module_name=f"{name}_o{opt_level}", opt_level=opt_level
        )
        test.assertEqual(
            result.stderr, expected_stderr, f"LLJIT O{opt_level}: {result.stderr}"
        )
        test.assertEqual(
            result.returncode,
            expected,
            f"LLJIT O{opt_level} returncode mismatch",
        )
    if not check_native:
        return
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{_REPO_ROOT}:{_REPO_ROOT / 'lljit' / 'src'}"
    with tempfile.TemporaryDirectory(prefix=f"cy_{name}_") as tmp_dir:
        src_path = Path(tmp_dir) / f"{name}.cy"
        src_path.write_text(source, encoding="utf-8")
        for opt_level in (0, 2):
            exe_path = Path(tmp_dir) / f"{name}_O{opt_level}"
            build = subprocess.run(
                [
                    str(_REPO_ROOT / "cy"),
                    "build",
                    str(src_path),
                    "-o",
                    str(exe_path),
                    f"-O{opt_level}",
                ],
                cwd=str(_REPO_ROOT),
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            test.assertEqual(
                build.returncode,
                0,
                f"native build O{opt_level} failed: {build.stdout}\n{build.stderr}",
            )
            proc = subprocess.run(
                [str(exe_path)],
                check=False,
                capture_output=True,
                text=True,
            )
            test.assertEqual(
                proc.stderr, expected_stderr, f"native O{opt_level} stderr: {proc.stderr}"
            )
            test.assertEqual(
                proc.returncode,
                expected,
                f"native O{opt_level} returncode mismatch",
            )


class LocalFieldAndRefInplaceReplacementIntegrationTests(unittest.TestCase):
    """Cover in-place replacement lifetimes for local class fields and same-function known-owner ``ref`` values."""

    def test_local_field_failed_ctor_skips_incomplete_and_cleans_sibling(self) -> None:
        source = """
fail: bool = False
destroyed_sum: int64 = 0
outer_destroyed: int64 = 0

class Item:
    tag: int64
    def __init__(self, tag: int64):
        self.tag = tag
        if fail and tag == 20:
            raise ValueError("new_field")
    def __del__(self):
        global destroyed_sum
        destroyed_sum = destroyed_sum + self.tag

class Holder:
    first: Item
    second: Item
    def __init__(self):
        self.first = Item(1)
        self.second = Item(2)
    def __del__(self):
        global outer_destroyed
        outer_destroyed = outer_destroyed + 1

def exercise():
    global fail
    holder = Holder()
    fail = True
    try:
        holder.second = Item(20)
    except ValueError:
        pass

def main() -> int64:
    exercise()
    # old second (2) destroyed once, incomplete (20) skipped, first (1) destroyed once,
    # outer __del__ called once -> 1 * 100 + (2 + 1) = 103
    return outer_destroyed * 100 + destroyed_sum
"""
        _run_lljit_and_native(
            self,
            source,
            name="local_field_failed_ctor",
            expected=103,
            check_native=True,
        )

    def test_local_field_throwing_old_dtor_not_called_twice_and_retry_works(
        self,
    ) -> None:
        source = """
arm: bool = False
old_dtor_calls: int64 = 0
destroyed_sum: int64 = 0

class Item:
    tag: int64
    def __init__(self, tag: int64):
        self.tag = tag
    def __del__(self):
        global old_dtor_calls, destroyed_sum
        destroyed_sum = destroyed_sum + self.tag
        if arm and self.tag == 2:
            old_dtor_calls = old_dtor_calls + 1
            if old_dtor_calls == 1:
                raise ValueError("old_field_dtor")

class Holder:
    first: Item
    second: Item
    def __init__(self):
        self.first = Item(1)
        self.second = Item(2)

def exercise_no_retry():
    global arm, destroyed_sum
    holder = Holder()
    arm = True
    try:
        holder.second = Item(5)
    except ValueError:
        destroyed_sum = 999

def exercise_with_retry():
    global arm, destroyed_sum
    holder = Holder()
    arm = True
    try:
        holder.second = Item(5)
    except ValueError:
        destroyed_sum = 999
    holder.second = Item(7)

def main() -> int64:
    global old_dtor_calls, destroyed_sum
    exercise_no_retry()
    first_phase = old_dtor_calls * 100 + destroyed_sum
    old_dtor_calls = 0
    destroyed_sum = 0
    exercise_with_retry()
    second_phase = old_dtor_calls * 100 + destroyed_sum
    # first_phase: old_dtor_calls=1, destroyed_sum=2+5+1=8 -> 108
    # second_phase: old_dtor_calls=1, destroyed_sum=2+5+7+1=15 -> 115
    if first_phase == 108 and second_phase == 115:
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="local_field_old_dtor_and_retry",
            expected=42,
            expected_stderr=(
                "Exception ignored in: Item.__del__\nValueError: old_field_dtor\n" * 2
            ),
            check_native=True,
        )

    def test_local_field_guarded_cleanup_on_dynamic_cleanup_stack(self) -> None:
        source = """
fail: bool = False
destroyed_sum: int64 = 0

class Item:
    tag: int64
    def __init__(self, tag: int64):
        self.tag = tag
        if fail and tag == 30:
            raise ValueError("dyn_field")
    def __del__(self):
        global destroyed_sum
        destroyed_sum = destroyed_sum + self.tag

class Holder:
    first: Item
    second: Item
    def __init__(self):
        self.first = Item(3)
        self.second = Item(4)

def exercise(flag: bool):
    global fail
    if flag:
        holder = Holder()
        fail = True
        try:
            holder.second = Item(30)
        except ValueError:
            pass

def main() -> int64:
    exercise(True)
    # old second (4) + sibling first (3) = 7; incomplete 30 skipped
    return destroyed_sum
"""
        _run_lljit_and_native(
            self,
            source,
            name="local_field_dynamic_stack",
            expected=7,
            check_native=True,
        )

    def test_local_field_whole_object_reinit_restores_field_flags(self) -> None:
        source = """
fail: bool = False
destroyed_sum: int64 = 0

class Item:
    tag: int64
    def __init__(self, tag: int64):
        self.tag = tag
        if fail and tag == 50:
            raise ValueError("field_fail")
    def __del__(self):
        global destroyed_sum
        destroyed_sum = destroyed_sum + self.tag

class Holder:
    first: Item
    second: Item
    def __init__(self):
        self.first = Item(1)
        self.second = Item(2)

def exercise():
    global fail
    holder = Holder()
    fail = True
    try:
        holder.second = Item(50)
    except ValueError:
        pass
    fail = False
    # Overwrite whole holder: old holder cleans only first (1), skips broken second;
    # new holder restores all field flags so both (1, 2) are cleaned at scope exit.
    holder = Holder()

def main() -> int64:
    exercise()
    # 2 (old second) + 1 (old first) + 2 (new second) + 1 (new first) = 6
    return destroyed_sum
"""
        _run_lljit_and_native(
            self,
            source,
            name="local_field_whole_reinit",
            expected=6,
        )

    def test_ref_local_failed_ctor_and_old_dtor_throw_static_and_dynamic(self) -> None:
        source = """
fail_ctor: bool = False
fail_dtor: bool = False
destroyed_sum: int64 = 0
dtor_throws: int64 = 0

class Item:
    tag: int64
    def __init__(self, tag: int64):
        self.tag = tag
        if fail_ctor and tag == 40:
            raise ValueError("ctor")
    def __del__(self):
        global destroyed_sum, dtor_throws
        destroyed_sum = destroyed_sum + self.tag
        if fail_dtor and self.tag == 9:
            dtor_throws = dtor_throws + 1
            if dtor_throws == 1:
                raise ValueError("dtor")

def exercise_static_ctor_fail():
    global fail_ctor
    item = Item(5)
    r: ref[Item] = ref(item)
    fail_ctor = True
    try:
        r() = Item(40)
    except ValueError:
        pass

def exercise_dynamic_ctor_fail(take_branch: bool):
    global fail_ctor
    if take_branch:
        item = Item(6)
        r: ref[Item] = ref(item)
        fail_ctor = True
        try:
            r() = Item(40)
        except ValueError:
            pass

def exercise_old_dtor_throw_and_retry():
    global fail_ctor, fail_dtor, destroyed_sum
    fail_ctor = False
    item = Item(9)
    r: ref[Item] = ref(item)
    fail_dtor = True
    try:
        r() = Item(11)
    except ValueError:
        destroyed_sum = 999
    fail_dtor = False
    r() = Item(12)

def main() -> int64:
    global destroyed_sum
    exercise_static_ctor_fail()
    a = destroyed_sum
    destroyed_sum = 0
    exercise_dynamic_ctor_fail(True)
    b = destroyed_sum
    destroyed_sum = 0
    exercise_old_dtor_throw_and_retry()
    c = destroyed_sum
    # a == 5 (40 skipped), b == 6 (40 skipped), c == 9 + 11 + 12 = 32, dtor_throws == 1
    if a == 5 and b == 6 and c == 32 and dtor_throws == 1:
        return 77
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="ref_local_static_and_dynamic",
            expected=77,
            expected_stderr=(
                "Exception ignored in: Item.__del__\nValueError: dtor\n"
            ),
            check_native=True,
        )

    def test_ref_conditional_selection_and_mixed_owners(self) -> None:
        source = """
fail: bool = False
destroyed_sum: int64 = 0
failed_destroys: int64 = 0

class Item:
    tag: int64
    def __init__(self, tag: int64):
        self.tag = tag
        if fail and tag == 80:
            raise ValueError("mixed_fail")
    def __del__(self):
        global destroyed_sum, failed_destroys
        if self.tag == 80:
            failed_destroys = failed_destroys + 1
        destroyed_sum = destroyed_sum + self.tag

class Holder:
    item: Item
    def __init__(self):
        self.item = Item(2)

def exercise(mode: int64):
    global fail
    local_item = Item(1)
    holder = Holder()
    xs: list[Item] = [Item(3)]
    arr: array[Item, 1] = array[Item, 1]([Item(4)])
    r: ref[Item] = ref(local_item)
    if mode == 1:
        r = ref(holder.item)
    elif mode == 2:
        r = ref(xs[0])
    elif mode == 3:
        r = ref(arr[0])
    alias: ref[Item] = r
    fail = True
    try:
        alias() = Item(80)
    except ValueError:
        pass
    fail = False

def main() -> int64:
    global destroyed_sum
    # Each mode owns items 1, 2, 3, 4 plus list/array literal temporaries (3, 4) -> 17;
    # incomplete Item(80) is skipped in all 4 owner modes.
    total: int64 = 0
    for mode in range(4):
        destroyed_sum = 0
        exercise(mode)
        if destroyed_sum != 17 or failed_destroys != 0:
            return mode + 1
        total = total + destroyed_sum
    return total
"""
        _run_lljit_and_native(
            self,
            source,
            name="ref_mixed_owners",
            expected=68,
            check_native=True,
        )

    def test_direct_ref_expr_deref_and_rebind_to_external_ref(self) -> None:
        source = """
fail: bool = False
destroyed_sum: int64 = 0

class Item:
    tag: int64
    def __init__(self, tag: int64):
        self.tag = tag
        if fail and tag == 90:
            raise ValueError("direct_fail")
    def __del__(self):
        global destroyed_sum
        destroyed_sum = destroyed_sum + self.tag

def passthrough(r: ref[Item]) -> ref[Item]:
    return r

def exercise():
    global fail
    a = Item(1)
    b = Item(2)
    fail = True
    try:
        ref(a)() = Item(90)
    except ValueError:
        pass
    fail = False
    # Rebind r from known local b to external passthrough(ref(b)) -> succeeds cleanly
    r: ref[Item] = ref(a)
    r = passthrough(ref(b))
    r() = Item(5)

def main() -> int64:
    exercise()
    # a destroyed once (1), 90 skipped; b old (2) destroyed then replaced by 5 -> 1 + 2 + 5 = 8
    return destroyed_sum
"""
        _run_lljit_and_native(
            self,
            source,
            name="direct_ref_and_rebind_external",
            expected=8,
            check_native=True,
        )


if __name__ == "__main__":
    unittest.main()
