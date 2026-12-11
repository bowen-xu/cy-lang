"""Verify dynamic owner destruction order across loops and exception paths."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class DynamicScopeCleanupIntegrationTests(unittest.TestCase):
    """Dynamic temporaries and regular owners should be cleaned up in reverse order of successful construction."""

    def _assert_execution(
        self, source: str, name: str, expected: int, *, expected_stderr: str = ""
    ) -> None:
        _, ir = compile_source(source)
        result = run_linked_main_result_isolated(ir, module_name=name)
        self.assertEqual(result.stderr, expected_stderr)
        self.assertEqual(result.returncode, expected)

    def test_multiple_sites_keep_runtime_reverse_order(self) -> None:
        self._assert_execution(
            """
            constructed: int64 = 0
            order: int64 = 0
            class Base:
                @interface
                def value(self) -> int64: ...
            class Tracked(Base):
                ident: int64
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    self.ident = constructed
                def __del__(self):
                    global order
                    order = order * 10 + self.ident
                def value(self) -> int64:
                    return self.ident

            def inspect(a: vref[Base], b: vref[Base]) -> bool:
                return a.value() > 0 and b.value() > 0

            def run():
                index = 0
                while inspect(vref[Base](Tracked()), vref[Base](Tracked())):
                    index = index + 1
                    if index == 2:
                        break

            def main() -> int64:
                run()
                if order == 4321 and constructed == 4:
                    return 1
                return 0
            """,
            "test_multiple_sites_keep_runtime_reverse_order",
            1,
        )

    def test_repeated_temporaries_interleave_with_local_owner(self) -> None:
        self._assert_execution(
            """
            constructed: int64 = 0
            order: int64 = 0
            class Base:
                @interface
                def value(self) -> int64: ...
            class Tracked(Base):
                ident: int64
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    self.ident = constructed
                def __del__(self):
                    global order
                    order = order * 10 + self.ident
                def value(self) -> int64:
                    return self.ident

            def check(a: vref[Base]) -> bool:
                return a.value() > 0

            def run():
                count = 0
                while check(vref[Base](Tracked())):
                    count = count + 1
                    if count == 2:
                        break
                guard = Tracked()
                count = 0
                while check(vref[Base](Tracked())):
                    count = count + 1
                    if count == 2:
                        break

            def main() -> int64:
                run()
                if order == 54321:
                    return 1
                return order
            """,
            "test_repeated_temporaries_interleave_with_local_owner",
            1,
        )

    def test_constructor_failure_cleans_previously_constructed_instances(self) -> None:
        self._assert_execution(
            """
            constructed: int64 = 0
            order: int64 = 0
            class Base:
                @interface
                def value(self) -> int64: ...
            class Tracked(Base):
                ident: int64
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    self.ident = constructed
                    if self.ident == 3:
                        raise ValueError("failed constructor")
                def __del__(self):
                    global order
                    order = order * 10 + self.ident
                def value(self) -> int64:
                    return self.ident

            def check(a: vref[Base]) -> bool:
                return a.value() > 0

            def run():
                while check(vref[Base](Tracked())):
                    pass

            def main() -> int64:
                try:
                    run()
                except ValueError:
                    return order
                return 0
            """,
            "test_constructor_failure_cleans_previously_constructed_instances",
            21,
        )

    def test_destructor_failure_cleans_remaining_instances(self) -> None:
        self._assert_execution(
            """
            constructed: int64 = 0
            order: int64 = 0
            class Base:
                @interface
                def value(self) -> int64: ...
            class Tracked(Base):
                ident: int64
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    self.ident = constructed
                def __del__(self):
                    global order
                    order = order * 10 + self.ident
                    if self.ident == 3:
                        raise ValueError("failed destructor")
                def value(self) -> int64:
                    return self.ident

            def check(a: vref[Base]) -> bool:
                return a.value() > 0

            def run():
                index = 0
                while check(vref[Base](Tracked())):
                    index = index + 1
                    if index == 3:
                        break

            def main() -> int64:
                try:
                    run()
                except ValueError:
                    return 99
                if order == 321:
                    return 1
                return order
            """,
            "test_destructor_failure_cleans_remaining_instances",
            1,
            expected_stderr=(
                "Exception ignored in: Tracked.__del__\n"
                "ValueError: failed destructor\n"
            ),
        )

