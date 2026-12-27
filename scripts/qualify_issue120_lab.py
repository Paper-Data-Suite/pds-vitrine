"""Offline isolated qualification launcher for an authenticated #120 package."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import uuid
from pathlib import Path

MARKER = ".pds-synthetic-lab.json"
ROOT_MARKER = {"schema": 1, "family": "pds-synthetic-lab-v1", "role": "lab"}
RUN_MARKER = {"schema": 1, "fixture_family": "pds-synthetic-lab-v1", "synthetic_only": True}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def plain(path: Path, directory: bool = True) -> None:
    require(path.is_absolute() and ".." not in path.parts, "noncanonical path")
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        require(not stat.S_ISLNK(info.st_mode) and
                not getattr(info, "st_file_attributes", 0) & 0x400, "linked/reparse path")
        require(stat.S_ISDIR(info.st_mode) if part != path or directory else
                stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unowned path type")
    require(path.resolve(strict=True) == path, "noncanonical path")


def digest(path: Path) -> str:
    plain(path, False)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def new_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, sort_keys=True, indent=2)
        handle.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab-root", type=Path, required=True)
    args = parser.parse_args()
    require(sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info >= (3, 11),
            "run with native Python 3.11+ -I -B")
    package = Path(__file__).absolute().parent
    plain(package)
    manifest_path = package / "SHA256SUMS.json"
    plain(manifest_path, False)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for relative, expected in manifest.items():
        rel = Path(relative)
        require(not rel.is_absolute() and not rel.drive and ".." not in rel.parts,
                "unsafe package member")
        require(digest(package / rel) == expected, f"package hash mismatch: {relative}")
    actual = {p.relative_to(package).as_posix() for p in package.rglob("*") if p.is_file()}
    require(actual == set(manifest) | {"SHA256SUMS.json"}, "unexpected package file set")
    core = package / "pds_core-0.6.9-py3-none-any.whl"
    candidate = package / "pds_vitrine-0.4.0-py3-none-any.whl"
    require(digest(core) == "1a0dd68593106c74a7dcb159cc642d424199f52708ea04385df129a430d3a9f4",
            "Core release hash mismatch")
    source = json.loads((package / "SOURCE.json").read_text(encoding="utf-8"))
    require(digest(candidate) == source["candidate_wheel_sha256"], "candidate mismatch")

    lab = args.lab_root
    plain(lab)
    plain(lab / MARKER, False)
    require(json.loads((lab / MARKER).read_text(encoding="utf-8")) == ROOT_MARKER,
            "not a verified PDS synthetic laboratory")
    parent = lab / "workspaces"
    plain(parent)
    run = parent / ("vitrine-issue120-" + uuid.uuid4().hex)
    run.mkdir()
    new_json(run / ".pds-vitrine-issue120-run.json", RUN_MARKER)
    profile = run / "profile"
    workspace = run / "workspace"
    profile.mkdir()
    workspace.mkdir()
    environment = {k: v for k, v in os.environ.items()
                   if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "COMSPEC", "LANG"}}
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                "XDG_CONFIG_HOME", "XDG_DATA_HOME", "TEMP", "TMP", "TMPDIR"):
        path = profile / key.lower()
        path.mkdir()
        environment[key] = str(path)
    environment.update(PDS_WORKSPACE_ROOT=str(workspace), PYTHONNOUSERSITE="1",
                       PYTHONDONTWRITEBYTECODE="1", PIP_CONFIG_FILE=os.devnull,
                       PIP_DISABLE_PIP_VERSION_CHECK="1")
    def command(args: list[str]) -> str:
        result = subprocess.run(args, cwd=profile, env=environment, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=900, check=False)
        if result.returncode:
            # Diagnostics only in the dedicated synthetic run.
            (run / "failure.log").write_text(result.stdout + result.stderr, encoding="utf-8")
            raise RuntimeError("qualification subprocess failed; inspect run failure.log")
        return result.stdout
    command([sys.executable, "-I", "-B", "-m", "venv", str(run / "venv")])
    python = run / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # Linux venv launcher can be a symlink to the base interpreter; the
    # venv installation and import ownership are checked by the child.
    command([str(python), "-I", "-B", "-m", "pip", "install", "--no-index", "--no-deps",
             str(core), str(candidate)])
    command([str(python), "-I", "-B", "-m", "pip", "check"])
    readback = """
import importlib.metadata as m, pathlib, sys, zipfile, hashlib
assert sys.prefix != sys.base_prefix
for file, dist, module in [(sys.argv[1], 'pds-core','pds_core'),
                           (sys.argv[2], 'pds-vitrine','vitrine')]:
    d=m.distribution(dist)
    root=pathlib.Path(d.locate_file('')).resolve()
    assert root.is_relative_to(pathlib.Path(sys.prefix).resolve())
    with zipfile.ZipFile(file) as z:
        names=[n for n in z.namelist() if n.startswith(module+'/') and not n.endswith('/')]
        for n in names:
            actual=root/n
            assert actual.is_file() and actual.read_bytes()==z.read(n), n
        assert names
    print(dist, len(names), hashlib.sha256(pathlib.Path(file).read_bytes()).hexdigest())
"""
    verified = command([str(python), "-I", "-B", "-c", readback, str(core), str(candidate)])
    (run / "installed-readback.txt").write_text(verified, encoding="utf-8")
    launch = "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('scripts.probe_issue120_installed',run_name='__main__')"
    output = command([str(python), "-I", "-B", "-c", launch, str(package / "fixture_support"), str(workspace)])
    receipt = json.loads(output.strip().splitlines()[-1])
    require(receipt["status"] == "VITRINE_ISSUE120_INSTALLED_SYNTHETIC_PASS", "probe did not pass")
    require(receipt.get("teacher_experience_status") == "VITRINE_ISSUE123_INSTALLED_SYNTHETIC_PASS",
            "shared teacher experience probe did not pass")
    receipt.update(source=source, core_wheel_sha256=digest(core), installed_byte_readback=True)
    new_json(run / "issue120-installed-receipt.json", receipt)
    print(json.dumps(receipt, sort_keys=True))
    print("Receipt:", run / "issue120-installed-receipt.json")


if __name__ == "__main__":
    main()
