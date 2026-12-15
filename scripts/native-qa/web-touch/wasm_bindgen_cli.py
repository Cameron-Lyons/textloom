#!/usr/bin/env python3
"""Install the wasm-bindgen CLI that matches a Cargo.lock, or check that match.

The browser-input CI job must use the same wasm-bindgen release as
`examples/native-editor/Cargo.lock`. Hardcoding the version next to a comment
that claimed a lockfile match let the two drift. This module is the single place
that reads the lockfile version and the known musl tarball checksums.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import tarfile
import tomllib
from pathlib import Path
from urllib.request import urlopen


# sha256 of wasm-bindgen-$version-x86_64-unknown-linux-musl.tar.gz from
# https://github.com/wasm-bindgen/wasm-bindgen/releases. Add a row when the
# lockfile moves to a release that has a musl CI asset.
MUSL_SHA256 = {
    "0.2.129": "82d12bb940e2d4e72e0d5605387fc1b8ca179044e012b620f0ce4e7440e8320e",
}

HOST = "x86_64-unknown-linux-musl"
REPO = "https://github.com/wasm-bindgen/wasm-bindgen/releases/download"


def lockfile_version(lockfile: Path) -> str:
    for package in tomllib.loads(lockfile.read_text(encoding="utf-8"))["package"]:
        if package["name"] == "wasm-bindgen":
            return package["version"]
    raise SystemExit(f"wasm-bindgen is missing from {lockfile}")


def musl_sha256(version: str) -> str:
    try:
        return MUSL_SHA256[version]
    except KeyError as error:
        raise SystemExit(
            f"no musl CI checksum for wasm-bindgen {version}; "
            f"add it to MUSL_SHA256 in {Path(__file__).name} when bumping the lockfile"
        ) from error


def release_name(version: str) -> str:
    return f"wasm-bindgen-{version}-{HOST}"


def install(lockfile: Path, destination: Path) -> Path:
    version = lockfile_version(lockfile)
    checksum = musl_sha256(version)
    release = release_name(version)
    archive = destination / "bindgen.tar.gz"
    destination.mkdir(parents=True, exist_ok=True)
    with urlopen(f"{REPO}/{version}/{release}.tar.gz", timeout=60) as response:
        archive.write_bytes(response.read())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != checksum:
        raise SystemExit(
            f"checksum mismatch for {release}.tar.gz: got {digest}, expected {checksum}"
        )
    with tarfile.open(archive, "r:gz") as tar:
        try:
            tar.extract(f"{release}/wasm-bindgen", path=destination, filter="data")
        except TypeError:
            tar.extract(f"{release}/wasm-bindgen", path=destination)
    archive.unlink()
    binary = destination / release / "wasm-bindgen"
    binary.chmod(binary.stat().st_mode | 0o111)
    return binary.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser(
        "check",
        help="Fail unless the lockfile wasm-bindgen version has a musl checksum",
    )
    check.add_argument("--lockfile", type=Path, required=True)

    install_cmd = sub.add_parser(
        "install",
        help="Download the musl CLI for the lockfile's wasm-bindgen version",
    )
    install_cmd.add_argument("--lockfile", type=Path, required=True)
    install_cmd.add_argument("--destination", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.command == "check":
        version = lockfile_version(args.lockfile)
        musl_sha256(version)
        print(f"wasm-bindgen CLI {version} has a musl CI checksum")
        return 0
    path = install(args.lockfile, args.destination)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
