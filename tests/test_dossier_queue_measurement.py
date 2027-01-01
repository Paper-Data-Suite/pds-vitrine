"""Small functional rehearsal of the sustained benchmark. No wall-clock gates."""

import sys

import pytest

from scripts.measure_dossier_queue import run


@pytest.mark.skipif(sys.platform != "linux", reason="Synthetic desktop lab")
def test_short_queue_export_reuse_and_interruption(capsys):
    run(3)
    assert capsys.readouterr().out.splitlines()[-1] == "pass 3"
