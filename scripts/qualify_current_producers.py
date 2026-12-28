"""Run genuine released producers with the locally built Vitrine candidate.

Supply an offline wheelhouse, or explicitly request GitHub release downloads.
The older issue 71 and 117 receipts stay independently reproducible.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

if __package__:
    from .verify_core_wheel import EXPECTED_CORE_VERSION, EXPECTED_CORE_WHEEL_SHA256
else:
    from verify_core_wheel import EXPECTED_CORE_VERSION, EXPECTED_CORE_WHEEL_SHA256

ROOT = Path(__file__).resolve().parents[1]
RELEASES = {
    "pds-core": (EXPECTED_CORE_VERSION, EXPECTED_CORE_WHEEL_SHA256),
    "scoreform": (
        "0.14.0",
        "11609dfbb8ea8c948a44b3fd5f34b3f3be4ce1f0d9319c688f759c6c3735fc53",
    ),
    "quillan": (
        "0.11.1",
        "394252b022cc3bc8528c5e4edb5982fc298cbd61e3c32c14a9132d6acc3b92dd",
    ),
    "pds-concord": (
        "0.3.4",
        "35fbebf4338420c83047f0cb4a09d06b22bb493abf4d67e6082e59ae4fc35b23",
    ),
}


def verified_wheels(stage: Path, offline: Path | None) -> list[Path]:
    wheels = []
    for name, (version, expected) in RELEASES.items():
        filename = f"{name.replace('-', '_')}-{version}-py3-none-any.whl"
        target = stage / filename
        if offline is None:
            repo = "pds-" + name.removeprefix("pds-")
            url = f"https://github.com/Paper-Data-Suite/{repo}/releases/download/v{version}/{filename}"
            with (
                urllib.request.urlopen(url, timeout=90) as response,
                target.open("xb") as out,
            ):
                shutil.copyfileobj(response, out)
        else:
            shutil.copyfile(offline / filename, target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"Release digest mismatch for {filename}")
        wheels.append(target)
    return wheels


def candidate_version(candidate: Path) -> str:
    """Reject a same-version release or another branch's wheel."""
    pkg = ROOT / "vitrine"
    tracked = (
        subprocess.check_output(["git", "ls-files", "-z", "--", "vitrine"], cwd=ROOT)
        .decode("utf-8")
        .split("\0")
    )
    expected = {name for name in tracked if name}
    with zipfile.ZipFile(candidate) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
        if (
            not expected
            or len(names) != len(set(names))
            or {n for n in names if ".dist-info/" not in n} != expected
        ):
            raise RuntimeError("Candidate package inventory mismatch")
        for name in sorted(expected):
            if archive.read(name) != (ROOT / name).read_bytes():
                raise RuntimeError(f"Candidate source mismatch: {name}")
    import ast

    version = next(
        ast.literal_eval(node.value)
        for node in ast.parse((pkg / "_version.py").read_text(encoding="utf-8")).body
        if isinstance(node, ast.Assign)
        and ast.unparse(node.targets[0]) == "__version__"
    )
    if candidate.name != f"pds_vitrine-{version}-py3-none-any.whl":
        raise RuntimeError("Unexpected candidate filename")
    return str(version)


def qualify(candidate: Path, wheelhouse: Path | None) -> None:
    with tempfile.TemporaryDirectory(prefix="vit-") as temp:
        stage = Path(temp).resolve()
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG"}
        }
        for key in (
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
            "TEMP",
            "TMP",
            "TMPDIR",
        ):
            folder = stage / key.lower()
            folder.mkdir()
            env[key] = str(folder)
        env.update(
            PDS_WORKSPACE_ROOT=str(stage / "unused"),
            PIP_CONFIG_FILE=os.devnull,
            PIP_DISABLE_PIP_VERSION_CHECK="1",
            PYTHONDONTWRITEBYTECODE="1",
        )
        wheels = verified_wheels(stage, wheelhouse)
        frozen = stage / candidate.name
        shutil.copyfile(candidate, frozen)
        version = candidate_version(frozen)
        print(
            "CANDIDATE",
            frozen.name,
            hashlib.sha256(frozen.read_bytes()).hexdigest(),
            flush=True,
        )
        print("RELEASES", json.dumps(RELEASES), flush=True)

        def run(*args: str | Path) -> None:
            subprocess.run(args, env=env, cwd=stage, check=True, timeout=1500)

        def install(name: str, packages: list[Path]) -> Path:
            root = stage / name
            run(sys.executable, "-I", "-B", "-m", "venv", root)
            python = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            options = (
                ["--no-index", "--find-links", str(wheelhouse)] if wheelhouse else []
            )
            run(
                python,
                "-I",
                "-m",
                "pip",
                "install",
                "--no-cache-dir",
                "--only-binary=:all:",
                *options,
                *packages,
                frozen,
            )
            run(python, "-I", "-m", "pip", "check")
            run(python, "-I", "-B", "-c", READBACK, *packages, frozen)
            return python

        live = install("live", wheels)
        verifier = install("verify", [wheels[0]])
        for file in (ROOT / "scripts").glob("live_installed_acceptance_*.py"):
            shutil.copyfile(file, stage / file.name)
        versions = {name: spec[0] for name, spec in RELEASES.items()}
        versions["pds-vitrine"] = version
        for mode in ("negative_matrix", "custody_verifier"):
            workspace = stage / mode
            work = stage / (mode + "-work")
            env["PDS_WORKSPACE_ROOT"] = str(workspace)
            run(
                live,
                "-I",
                "-B",
                "-c",
                JOURNEY,
                ROOT,
                workspace,
                work,
                mode,
                json.dumps(versions),
            )
        sealed = stage / "custody_verifier-work"
        env["PDS_WORKSPACE_ROOT"] = str(sealed / "sealed-verifier-workspace")
        run(
            verifier,
            "-I",
            "-B",
            stage / "live_installed_acceptance_verifier.py",
            "--workspace",
            env["PDS_WORKSPACE_ROOT"],
            "--request",
            sealed / "sealed-verifier-request.json",
        )
    print("CURRENT_PRODUCERS_PASS")


READBACK = """
import sys, zipfile, pathlib, importlib.metadata as m
for arg in sys.argv[1:]:
    name, version, *_ = pathlib.Path(arg).name.split('-')
    d = m.distribution(name)
    root = pathlib.Path(d.locate_file('')).resolve()
    assert d.version == version and root.is_relative_to(pathlib.Path(sys.prefix))
    with zipfile.ZipFile(arg) as z:
        files = [f for f in z.namelist() if '.dist-info/' not in f and not f.endswith('/')]
        assert files
        for f in files:
            assert (root/f).read_bytes() == z.read(f), f
        print('INSTALLED', name, version, len(files))
"""

JOURNEY = """
import sys, json, pathlib
sys.path.insert(0, str(pathlib.Path.cwd()))
import live_installed_acceptance_scenario as scenario
repo, workspace, work, mode, versions = sys.argv[1:]
result = scenario.run(repository=pathlib.Path(repo), workspace=pathlib.Path(workspace),
                      work_root=pathlib.Path(work), expected_versions=json.loads(versions),
                      **{mode: True})
assert result['full_acceptance_ready'] and not result['fixture_registry_used']
assert {k:v['candidate_count'] for k,v in result['candidate_discovery'].items()} == {
    'scoreform':2, 'quillan':4, 'concord':2}
print(json.dumps(result, sort_keys=True))
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--wheelhouse", type=Path)
    group.add_argument("--download", action="store_true")
    args = parser.parse_args()
    qualify(
        args.candidate.resolve(), args.wheelhouse.resolve() if args.wheelhouse else None
    )
