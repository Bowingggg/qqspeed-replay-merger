"""Authorized resource bootstrap for QQSpeed Replay Merger.

The two fixed recordings (native_double.sav.z / rose_reference.sav.z) are not
part of the source tree. This tool keeps the build honest:

  python tools/resources.py status
  python tools/resources.py verify
  python tools/resources.py install <resource-directory>
  python tools/resources.py fetch --url URL [--keep-zip PATH]

`install` copies a directory shaped like:
  <dir>/qqmerge/resources/native_double.sav.z
  <dir>/qqmerge/resources/rose_reference.sav.z
`fetch` downloads a resource package from an explicit URL you provide. The
repository does not publish these recordings (they contain recording-embedded
identity fields), so there is no default source.

Nothing is ever overwritten with a hash mismatch, and verification covers all
entries in resource-lock.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "resource-lock.json").read_text(encoding="utf-8"))


def canonical_bytes(path: Path, record: dict) -> bytes:
    """Return the bytes a locked entry is hashed as.

    Text resources are locked in canonical LF form so that a Windows checkout
    (core.autocrlf=true), a Linux checkout and a GitHub ZIP download all verify
    identically. Binary resources are hashed byte-exactly.
    """
    data = path.read_bytes()
    if record.get("eol") == "lf":
        data = data.replace(b"\r\n", b"\n")
    return data


def digest(path: Path, record: dict | None = None) -> str:
    if record is not None:
        return hashlib.sha256(canonical_bytes(path, record)).hexdigest()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(path: Path, record: dict) -> str:
    if not path.is_file():
        return "MISSING"
    data = canonical_bytes(path, record)
    if len(data) != record["bytes"]:
        return "SIZE_MISMATCH"
    return "OK" if hashlib.sha256(data).hexdigest() == record["sha256"] else "HASH_MISMATCH"


def report() -> dict[str, str]:
    return {name: check(ROOT / name, rec) for name, rec in LOCK.items()}


def cmd_status(_args) -> int:
    for name, state in report().items():
        print(f"{state:14s} {name}")
    return 0


def cmd_verify(_args) -> int:
    states = report()
    bad = {k: v for k, v in states.items() if v != "OK"}
    for name, state in states.items():
        print(f"{state:14s} {name}")
    if bad:
        print("\nMissing or mismatched resources. Install your own authorized copy:")
        print("  python tools/resources.py install <authorized-resource-dir>")
        print("Both recordings contain recording-embedded identity fields, so this") 
        print("repository deliberately does not publish them.")
        return 1
    print(f"\nRESOURCES_VERIFIED {len(states)}")
    return 0


def install_from(base: Path) -> None:
    # Only entries that are absent from the checkout need a source. Locked
    # files that already verify (for example the manifest and map catalog that
    # ship with the repository) are left untouched, so a resource package that
    # contains only the two recordings is sufficient.
    pending: list[str] = []
    for name, rec in LOCK.items():
        dest = ROOT / name
        state = check(dest, rec)
        if state == "OK":
            continue
        if state != "MISSING":
            raise SystemExit(f"REFUSE_TO_OVERWRITE_MISMATCHED {name}")
        src = base / name
        if check(src, rec) != "OK":
            raise SystemExit(f"SOURCE_MISSING_OR_HASH_MISMATCH {name}")
        pending.append(name)
    for name in pending:
        dest = ROOT / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        rec = LOCK[name]
        if rec.get("eol") == "lf":
            # store canonical text bytes regardless of the source checkout
            dest.write_bytes(canonical_bytes(base / name, rec))
        else:
            shutil.copy2(base / name, dest)
        print(f"installed {name}")
    if not pending:
        print("nothing to install: all locked resources already verified")


def cmd_install(args) -> int:
    base = Path(args.source).resolve()
    if not base.is_dir():
        raise SystemExit(f"not a directory: {base}")
    install_from(base)
    return cmd_verify(args)


def cmd_fetch(args) -> int:
    if not args.url:
        raise SystemExit(
            "This repository does not publish the two fixed recordings.\n"
            "Provide your own authorized copy with:\n"
            "  python tools/resources.py install <directory>\n"
            "or point --url at a package you are allowed to use."
        )
    url = args.url
    print(f"downloading {url}")
    with tempfile.TemporaryDirectory(prefix="qqspeed_resources_") as tmp:
        tmp = Path(tmp)
        archive = tmp / "resources.zip"
        with urllib.request.urlopen(url, timeout=120) as resp, archive.open("wb") as out:
            shutil.copyfileobj(resp, out)
        if args.keep_zip:
            shutil.copy2(archive, args.keep_zip)
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(tmp / "unpacked")
        base = tmp / "unpacked"
        if not (base / "qqmerge/resources/native_double.sav.z").is_file():
            # tolerate a package that stores only the two recordings, either
            # flat or under qqmerge/resources/
            flat = tmp / "unpacked" / "qqmerge" / "resources"
            staged = tmp / "staged"
            use = None
            if (flat / "native_double.sav.z").is_file():
                use = flat
            elif (base / "native_double.sav.z").is_file():
                use = base
            if use is None:
                raise SystemExit("resource package layout not recognised")
            for name in LOCK:
                src = use / Path(name).name
                if src.is_file():
                    dest = staged / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dest)
            base = staged
        install_from(base)
    return cmd_verify(args)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status", help="show which locked resources are present")
    sub.add_parser("verify", help="verify every locked resource (build gate)")
    p = sub.add_parser("install", help="install resources from a local directory")
    p.add_argument("source")
    p = sub.add_parser("fetch", help="download a resource package from an explicit URL")
    p.add_argument("--url", default=None)
    p.add_argument("--keep-zip", default=None)
    args = parser.parse_args(argv)
    return {"status": cmd_status, "verify": cmd_verify, "install": cmd_install, "fetch": cmd_fetch}[args.action](args)


if __name__ == "__main__":
    sys.exit(main())
