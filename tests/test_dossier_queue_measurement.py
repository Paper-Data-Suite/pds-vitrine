"""Small functional rehearsal of the sustained benchmark. No wall-clock gates."""

import sys

import pytest

from scripts.measure_dossier_queue import run


@pytest.mark.skipif(sys.platform != "linux", reason="Synthetic desktop lab")
@pytest.mark.parametrize("shared", [False, True])
def test_short_queue_export_reuse_and_interruption(capsys, shared):
    run(3, shared=shared)
    assert capsys.readouterr().out.splitlines()[-1] == "pass 3"
