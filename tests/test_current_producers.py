from __future__ import annotations

import hashlib
import zipfile

import pytest

from scripts import qualify_current_producers as current


def test_release_identity_and_offline_rejection(tmp_path, monkeypatch):
    assert {k: v[0] for k, v in current.RELEASES.items()} == {
        "pds-core": "0.6.9",
        "scoreform": "0.14.0",
        "quillan": "0.11.1",
        "pds-concord": "0.3.4",
    }
    cache = tmp_path / "cache"
    cache.mkdir()
    stage = tmp_path / "stage"
    stage.mkdir()
    monkeypatch.setattr(
        current,
        "RELEASES",
        {
            "pds-concord": ("0.3.4", hashlib.sha256(b"official").hexdigest()),
        },
    )
    wheel = cache / "pds_concord-0.3.4-py3-none-any.whl"
    wheel.write_bytes(b"development")
    with pytest.raises(RuntimeError, match="digest mismatch"):
        current.verified_wheels(stage, cache)
    wheel.write_bytes(b"official")
    assert current.verified_wheels(stage, cache) == [stage / wheel.name]


def test_incomplete_same_version_wheel_refused(tmp_path):
    wheel = tmp_path / "pds_vitrine-0.4.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("vitrine/_version.py", '__version__ = "0.4.0"')
    with pytest.raises(RuntimeError, match="inventory mismatch"):
        current.candidate_version(wheel)
