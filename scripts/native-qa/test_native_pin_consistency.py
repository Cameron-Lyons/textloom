"""Prepared native crate pins must stay in lockstep across the repo.

`prepare_native.py` is the source of truth for patched crate directory names
(egui-0.37.0, winit-0.30.13, …). `scripts/check-release.sh` and the CI workflows
repeat those names in path patches and package ids. An egui/winit/AccessKit
upgrade that updates only some of them leaves release checks or browser-input
pointing at directories that prepare never creates.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import prepare_native


ROOT = Path(__file__).resolve().parents[2]
CHECK_RELEASE = ROOT / "scripts" / "check-release.sh"
CI_WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

# Directory names like egui-0.37.0 / accesskit_windows-0.35.2.
PACKAGE_DIR = re.compile(
    r"\b(?:"
    r"accesskit_atspi_common|accesskit_consumer|accesskit_unix|accesskit_windows|"
    r"eframe|egui-winit|egui|winit"
    r")-\d+\.\d+\.\d+\b"
)
# cargo pkgid forms like egui@0.37.0.
PACKAGE_ID = re.compile(
    r"\b(?:"
    r"accesskit_atspi_common|accesskit_consumer|accesskit_unix|accesskit_windows|"
    r"eframe|egui-winit|egui|winit"
    r")@\d+\.\d+\.\d+\b"
)


def prepared_directories() -> set[str]:
    names: set[str] = set()
    for crates in prepare_native.PROFILES.values():
        for package, _checksum, _patches in crates:
            names.add(package)
    return names


def references_in(text: str) -> set[str]:
    found = set(PACKAGE_DIR.findall(text))
    for package_id in PACKAGE_ID.findall(text):
        name, version = package_id.split("@", 1)
        found.add(f"{name}-{version}")
    return found


class NativePinConsistencyTests(unittest.TestCase):
    def test_check_release_only_references_prepared_crate_directories(self):
        prepared = prepared_directories()
        referenced = references_in(CHECK_RELEASE.read_text(encoding="utf-8"))
        self.assertTrue(referenced, "check-release.sh should name prepared crates")
        unknown = sorted(referenced - prepared)
        self.assertEqual(
            unknown,
            [],
            "scripts/check-release.sh names prepared crates that are not in "
            "scripts/native-qa/prepare_native.py PROFILES; update PROFILES and the "
            "matching patch files together, or drop the stale path from check-release.sh. "
            f"Unknown: {unknown}",
        )

    def test_ci_workflows_only_reference_prepared_crate_directories(self):
        prepared = prepared_directories()
        for workflow in CI_WORKFLOWS:
            referenced = references_in(workflow.read_text(encoding="utf-8"))
            unknown = sorted(referenced - prepared)
            self.assertEqual(
                unknown,
                [],
                f"{workflow.relative_to(ROOT)} names prepared crates that are not in "
                "scripts/native-qa/prepare_native.py PROFILES; update PROFILES and the "
                "matching patch files together, or drop the stale path from the workflow. "
                f"Unknown: {unknown}",
            )

    def test_check_release_covers_every_prepared_crate_used_for_native_host_checks(self):
        # The release script patches the native host with every profile except
        # crates that exist only in the web profile. A forgotten package in the
        # pkgid loop is how a patch stops being verified.
        web_only = {
            package
            for package, _checksum, _patches in prepare_native.PROFILES["eframe-web"]
        } - {
            package
            for name, crates in prepare_native.PROFILES.items()
            if name != "eframe-web"
            for package, _checksum, _patches in crates
        }
        prepared = prepared_directories() - web_only
        referenced = references_in(CHECK_RELEASE.read_text(encoding="utf-8"))
        missing = sorted(prepared - referenced)
        self.assertEqual(
            missing,
            [],
            "scripts/check-release.sh does not mention every native prepared crate "
            "from prepare_native.py; add the path patch and pkgid check for: "
            f"{missing}",
        )


if __name__ == "__main__":
    unittest.main()
