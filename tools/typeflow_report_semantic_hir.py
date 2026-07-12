"""Run TypeFlow report-mode comparisons over semantic Cy HIR files.

The executable facade preserves historical imports while implementation is
grouped by loading/serialization, embedded-source extraction, aggregation,
analysis isolation, and CLI orchestration.
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import _typeflow_report_analysis as _analysis
from tools import _typeflow_report_cli as _cli
from tools import _typeflow_report_core as _core
from tools import _typeflow_report_embedded as _embedded
from tools import _typeflow_report_summary as _summary


# Re-export the complete historical module surface, including private helpers
# used by repository tests and one-off audit scripts.
for _implementation in (_core, _embedded, _summary, _analysis, _cli):
    for _name, _value in vars(_implementation).items():
        if not _name.startswith("__"):
            globals().setdefault(_name, _value)

main = _cli.main


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
