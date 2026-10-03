"""external lifecycle prepare-07 检查状态工厂的结构门禁。"""

from __future__ import annotations

import unittest

from tools.compiler_gate_steps.external_lifecycle_prepare_07_checks import (
    initial_external_lifecycle_prepare_07_checks,
)

__all__: list[str] = ["ExternalLifecyclePrepare07ChecksTests"]


class ExternalLifecyclePrepare07ChecksTests(unittest.TestCase):
    """验证 prepare-07 的检查状态以独立、fail-closed 的值对象初始化。"""

    def test_factory_initializes_every_check_to_false(self) -> None:
        """所有检查项必须从失败状态开始，避免漏检被默认为通过。"""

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
        """不同生命周期场景的结果字典不得共享可变对象。"""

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
