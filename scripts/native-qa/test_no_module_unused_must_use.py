"""Forbid module-wide `unused_must_use` allowances.

`InputOutcome` is `#[must_use]`. A module-level `#[allow(unused_must_use)]` on
the winit adapter tests silenced every discarded outcome in that module, so new
must-use API returns could be dropped without a local decision. Tests that do
not need an outcome should pass it to a helper that reads its fields, or assert
on it.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RUST_FILES = list((ROOT / "src").rglob("*.rs")) + list((ROOT / "tests").rglob("*.rs"))
RUST_FILES += list((ROOT / "examples").rglob("*.rs"))
RUST_FILES += list((ROOT / "scripts").rglob("*.rs"))

MODULE_ALLOW = re.compile(
    r"(?m)^[ \t]*#\[allow\(\s*unused_must_use\s*\)\]\s*\n[ \t]*(?:pub(?:\([^)]*\))?\s+)?mod\s+"
)


class NoModuleUnusedMustUseTests(unittest.TestCase):
    def test_no_module_level_unused_must_use_allowance(self):
        offenders = []
        for path in RUST_FILES:
            text = path.read_text(encoding="utf-8")
            if MODULE_ALLOW.search(text):
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(
            offenders,
            [],
            "module-level #[allow(unused_must_use)] is forbidden; discard or assert "
            "each #[must_use] value locally (see discard() in src/adapter/winit.rs "
            f"tests). Offenders: {offenders}",
        )


if __name__ == "__main__":
    unittest.main()
