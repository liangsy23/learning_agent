import pytest
from learning import experiment_catalog as catalog


def test_move_probe_and_identify_peaks():
    seed = {"speed": 200000000, "delay_us": 0.8}
    first = catalog.verify("echo", seed, catalog.initial_controls("echo", seed))
    assert first["position"] == 80 and first["samples"][20] == 1
    assert first["samples"][100] == 0.7
    moved = catalog.verify("echo", seed, dict(position=120, emit=0, echo=1.2))
    assert moved["samples"][140] == 0.7
    assert moved["estimate"] == 120 and moved["on_peaks"]
    missed = catalog.verify("echo", seed, dict(position=120, emit=0.1, echo=1.2))
    assert missed["estimate"] == pytest.approx(110) and not missed["on_peaks"]
    for bad in [
        dict(position=80, emit=0.1, echo=0.1),
        dict(position=80, speed=1),
        dict(position=80, echo=1),
        dict(position=0),
        dict(position=True),
    ]:
        with pytest.raises(ValueError):
            catalog.verify("echo", seed, bad)


def test_changes_only_student_controls():
    seed = dict(r=30, x=40)
    first = catalog.verify("impedance", seed, catalog.initial_controls("impedance", seed))
    assert first["before"]["swr"] == pytest.approx(3)
    assert first["after"]["swr"] == pytest.approx(5 / 3)
    assert catalog.verify("impedance", seed, dict(r=50, x=40, xs=-40))["after"]["matched"]
    for bad in [dict(r=50, x=40, xs=-40, z0=100), dict(r=50, x=40, xs=500), dict(r=50, x=40, matched=True)]:
        with pytest.raises(ValueError):
            catalog.verify("impedance", seed, bad)
