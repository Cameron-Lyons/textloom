"""CI MSRV toolchains must match every package.rust-version.

The repository records its minimum compiler as `rust-version = "1.95"` in each
Cargo.toml, and CI installs `1.95.0` in the MSRV and minimal-versions jobs.
Those literals have already had to stay aligned when the floor was introduced
and when QA packages gained their own `rust-version`. A bump that updates only
Cargo.toml or only the workflow leaves the advertised MSRV and the tested
compiler disagreeing.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MANIFESTS = [
    ROOT / "Cargo.toml",
    ROOT / "examples" / "native-editor" / "Cargo.toml",
    ROOT / "scripts" / "qa-tools" / "Cargo.toml",
    ROOT / "scripts" / "windows-vm" / "winit-harness" / "Cargo.toml",
]
CI = ROOT / ".github" / "workflows" / "ci.yml"

RUST_VERSION = re.compile(r'(?m)^rust-version\s*=\s*"([^"]+)"\s*$')
# Explicit MSRV pins in CI (not "stable" / "nightly").
TOOLCHAIN_PIN = re.compile(
    r"""(?x)
    (?:toolchain|rust-version)\s*:\s*'(\d+\.\d+(?:\.\d+)?)'
    | cargo\s+\+(\d+\.\d+(?:\.\d+)?)
    """
)


def normalize(version: str) -> str:
    parts = version.split(".")
    while len(parts) < 3:
        parts.append("0")
    return ".".join(parts[:3])


def manifest_msrv() -> str:
    versions = {}
    for manifest in MANIFESTS:
        match = RUST_VERSION.search(manifest.read_text(encoding="utf-8"))
        if match is None:
            raise AssertionError(f"{manifest.relative_to(ROOT)} has no rust-version")
        versions[str(manifest.relative_to(ROOT))] = normalize(match.group(1))
    unique = set(versions.values())
    if len(unique) != 1:
        raise AssertionError(f"rust-version disagrees across packages: {versions}")
    return unique.pop()


class MsrvConsistencyTests(unittest.TestCase):
    def test_every_package_declares_the_same_rust_version(self):
        msrv = manifest_msrv()
        for manifest in MANIFESTS:
            match = RUST_VERSION.search(manifest.read_text(encoding="utf-8"))
            self.assertEqual(normalize(match.group(1)), msrv)

    def test_ci_msrv_pins_match_package_rust_version(self):
        msrv = manifest_msrv()
        workflow = CI.read_text(encoding="utf-8")
        pins = []
        for match in TOOLCHAIN_PIN.finditer(workflow):
            pins.append(normalize(next(group for group in match.groups() if group)))
        self.assertTrue(pins, "ci.yml should pin the MSRV toolchain explicitly")
        wrong = sorted({pin for pin in pins if pin != msrv})
        self.assertEqual(
            wrong,
            [],
            "`.github/workflows/ci.yml` pins a compiler that does not match "
            f"package.rust-version {msrv}; update every MSRV toolchain / "
            f"rust-version / cargo +version pin together. Wrong pins: {wrong}",
        )


if __name__ == "__main__":
    unittest.main()
