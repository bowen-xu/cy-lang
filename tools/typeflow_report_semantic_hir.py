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

from tools._typeflow_report_analysis import terminate_worker_process
from tools._typeflow_report_cli import main

__all__: list[str] = ["main"]

_terminate_worker_process = terminate_worker_process


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
