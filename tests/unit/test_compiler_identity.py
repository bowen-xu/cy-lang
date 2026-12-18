"""Unit tests for the content digest of the compiler's own sources."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cyc.compiler_identity import distribution_fingerprint


def _write(root: Path, relative: str, payload: str) -> Path:
    path = root / relative
    _ = path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(payload, encoding="utf-8")
    return path


class DistributionFingerprintTests(unittest.TestCase):
    def test_tracks_sources_not_noise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tracked = _write(root, "cyc/compiler.py", "value = 1\n")
            baseline = distribution_fingerprint(str(root))

            self.assertEqual(baseline, distribution_fingerprint(str(root)))
            _ = _write(root, "cyc/__pycache__/compiler.pyc", "stale")
            _ = _write(root, "cyc/tests/test_compiler.py", "value = 2\n")
            _ = _write(root, "cyc/notes.md", "value = 3\n")
            # The digest is memoized per process, as a compiler never rewrites itself.
            distribution_fingerprint.cache_clear()
            self.assertEqual(baseline, distribution_fingerprint(str(root)))

            _ = tracked.write_text("value = 2\n", encoding="utf-8")
            distribution_fingerprint.cache_clear()

            self.assertNotEqual(baseline, distribution_fingerprint(str(root)))

    def test_real_distribution_is_a_stable_digest(self) -> None:
        fingerprint = distribution_fingerprint()

        self.assertEqual(len(fingerprint), 64)
        self.assertEqual(fingerprint, distribution_fingerprint())
        _ = int(fingerprint, 16)


if __name__ == "__main__":
    unittest.main()
