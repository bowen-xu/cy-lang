"""Structural gate for the external lifecycle prepare-07 check-state factory."""

from __future__ import annotations

import unittest

from tools.compiler_gate_steps.external_lifecycle_prepare_07_checks import (
    initial_external_lifecycle_prepare_07_checks,
)

__all__: list[str] = ["ExternalLifecyclePrepare07ChecksTests"]


class ExternalLifecyclePrepare07ChecksTests(unittest.TestCase):
    """Verify that prepare-07 check state initializes with isolated, fail-closed value objects."""

    def test_factory_initializes_every_check_to_false(self) -> None:
        """All check items must start in a failed state so skipped checks do not default to passing."""

        checks = initial_external_lifecycle_prepare_07_checks()
        groups = (
            checks.dependency_module_global_variant_list_rollback,
            checks.dependency_module_global_array_list_lifecycle,
            checks.dependency_module_global_array_list_rollback,
            checks.dependency_module_global_tuple_set_lifecycle,
            checks.dependency_module_global_tuple_set_rollback,
            checks.dependency_module_global_tuple_dict_list_lifecycle,
            checks.dependency_module_global_tuple_dict_list_rollback,
        )

        self.assertTrue(groups)
        for group in groups:
            with self.subTest(group=group):
                self.assertTrue(group)
                self.assertFalse(any(group.values()))

    def test_factory_returns_independent_check_groups(self) -> None:
        """Result dictionaries across different lifecycle scenarios must not share mutable objects."""

        checks = initial_external_lifecycle_prepare_07_checks()
        groups = (
            checks.dependency_module_global_variant_list_rollback,
            checks.dependency_module_global_array_list_lifecycle,
            checks.dependency_module_global_array_list_rollback,
            checks.dependency_module_global_tuple_set_lifecycle,
            checks.dependency_module_global_tuple_set_rollback,
            checks.dependency_module_global_tuple_dict_list_lifecycle,
            checks.dependency_module_global_tuple_dict_list_rollback,
        )

        self.assertEqual(len(groups), len({id(group) for group in groups}))


if __name__ == "__main__":
    _ = unittest.main()
