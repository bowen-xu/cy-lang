import json
import unittest
from pathlib import Path

from typeflow.fixtures import run_fixture


class TypeFlowFixtureTests(unittest.TestCase):
    def test_typeflow_golden_fixtures(self):
        fixture_dir = Path(__file__).resolve().parents[1] / "fixtures" / "typeflow"
        for path in sorted(fixture_dir.glob("*.json")):
            cases = json.loads(path.read_text())
            for case in cases:
                with self.subTest(fixture=path.name, case=case["name"]):
                    run_fixture(case)


if __name__ == "__main__":
    unittest.main()
