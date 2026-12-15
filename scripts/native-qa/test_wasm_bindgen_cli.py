"""The browser-input wasm-bindgen CLI must track the native example lockfile."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "web-touch"))
import wasm_bindgen_cli  # noqa: E402


ROOT = HERE.parent.parent
LOCKFILE = ROOT / "examples" / "native-editor" / "Cargo.lock"
CI = ROOT / ".github" / "workflows" / "ci.yml"


class WasmBindgenCliTests(unittest.TestCase):
    def test_lockfile_version_has_a_musl_checksum(self):
        version = wasm_bindgen_cli.lockfile_version(LOCKFILE)
        self.assertEqual(
            wasm_bindgen_cli.musl_sha256(version),
            wasm_bindgen_cli.MUSL_SHA256[version],
        )

    def test_missing_checksum_names_the_fix(self):
        with self.assertRaises(SystemExit) as caught:
            wasm_bindgen_cli.musl_sha256("0.0.0-missing")
        message = str(caught.exception)
        self.assertIn("0.0.0-missing", message)
        self.assertIn("MUSL_SHA256", message)
        self.assertIn("bumping the lockfile", message)

    def test_check_rejects_a_lockfile_version_without_a_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            lockfile = Path(tmp) / "Cargo.lock"
            lockfile.write_text(
                'version = 4\n\n[[package]]\nname = "wasm-bindgen"\nversion = "9.9.9"\n',
                encoding="utf-8",
            )
            with self.assertRaises(SystemExit) as caught:
                wasm_bindgen_cli.main(["check", "--lockfile", str(lockfile)])
            self.assertIn("9.9.9", str(caught.exception))

    def test_browser_input_job_installs_through_this_module(self):
        # The job used to hardcode 0.2.129 beside a comment that claimed a
        # lockfile match. Installing through this module is what keeps them equal.
        workflow = CI.read_text(encoding="utf-8")
        self.assertIn("web-touch/wasm_bindgen_cli.py install", workflow)
        self.assertNotIn("wasm-bindgen-0.2.129-x86_64-unknown-linux-musl", workflow)

    def test_install_refuses_a_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lockfile = root / "Cargo.lock"
            lockfile.write_text(
                'version = 4\n\n[[package]]\nname = "wasm-bindgen"\nversion = "0.2.129"\n',
                encoding="utf-8",
            )
            destination = root / "out"
            with mock.patch.object(wasm_bindgen_cli, "urlopen") as urlopen:
                response = mock.Mock()
                response.read.return_value = b"not-the-release"
                response.__enter__ = mock.Mock(return_value=response)
                response.__exit__ = mock.Mock(return_value=False)
                urlopen.return_value = response
                with self.assertRaises(SystemExit) as caught:
                    wasm_bindgen_cli.install(lockfile, destination)
            self.assertIn("checksum mismatch", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
