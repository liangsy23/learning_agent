"""Independent numerical oracles and server-side boundaries for both practicals."""

import math

import pytest

from learning import experiment_catalog as catalog
from learning.learning_skills import describe


def test_a_lab_case_repeated_as_a_quiz_is_still_one_variant():
    direction, matched = catalog.grade(
        "impedance", {"r": 30, "x": -40}, {"direction": "positive", "match": False}
    )
    for row in (direction, matched):
        assert row["variant"] == describe(row["question"])["variant"]
    repeated = describe("负载 30 − j40 Ω，Z₀ = 50 Ω。完全抵消虚部后是否匹配？")
    assert matched["variant"] == repeated["variant"] != direction["variant"]
    assert repeated["variant"] != describe("负载 30 + j40 Ω，Z₀ = 50 Ω。是否匹配？")["variant"]
    assert repeated["variant"] != describe("负载 35 − j40 Ω，Z₀ = 50 Ω。是否匹配？")["variant"]
    assert repeated["variant"] != describe("负载 30 − j40 Ω，Z₀ = 75 Ω。是否匹配？")["variant"]


def test_reordered_times_and_common_velocity_formats_match_the_echo_probe():
    (echo,) = catalog.grade("echo", {"speed": 2e8, "delay_us": 0.8}, {"meters": 80})
    assert echo["variant"] == describe(echo["question"])["variant"]
    for speed in ("2×10⁸", "2e8", "200000000", "2 × 10^8"):
        prompt = f"往返时差 800 ns，速度 {speed} m/s。反射点距离是多少？"
        assert echo["variant"] == describe(prompt)["variant"]
    assert echo["variant"] != describe("往返时差 0.8 μs，速度 1.6×10⁸ m/s。求断点距离。")["variant"]
    assert echo["variant"] != describe("往返时差 680 ns，速度 2×10⁸ m/s。求断点距离。")["variant"]


@pytest.mark.parametrize(
    "r,x,xs,real,imag,swr",
    [
        (30, 40, 0, 0, 0.5, 3),
        (30, -40, 0, 0, -0.5, 3),
        (30, 40, -40, -0.25, 0, 5 / 3),
        (50, 40, -40, 0, 0, 1),
        (25, -25, 25, -1 / 3, 0, 2),
        (125, 62, -62, 3 / 7, 0, 2.5),
    ],
)
def test_series(r, x, xs, real, imag, swr):
    result = catalog.impedance(r, x, xs)
    assert result["real"] == pytest.approx(real)
    assert result["imag"] == pytest.approx(imag)
    assert result["swr"] == pytest.approx(swr)
    assert result["magnitude"] == pytest.approx(abs(complex(real, imag)))
    assert result["matched"] is (swr == 1)
    assert result["r"] == r and result["residual"] == x + xs


def test_lossless_and_tolerance():
    full = catalog.impedance(0, 20, -21)
    assert full["total"] and full["swr"] is None and not full["matched"]
    assert catalog.impedance(50.0000001, -5, 5)["matched"]
    assert not catalog.impedance(49.8, -5, 5)["matched"]
    assert catalog.impedance(75, -18, 18, z0=75)["matched"]
    for r in range(1, 201, 3):
        for x in range(-95, 100, 11):
            a = catalog.impedance(r, x, 2)
            b = catalog.impedance(r, -x, -2)
            assert a["swr"] >= 1 and a["swr"] == pytest.approx(b["swr"])
            assert a["imag"] == pytest.approx(-b["imag"])
            assert a["matched"] == (r == 50 and x == -2)


@pytest.mark.parametrize(
    "args",
    [
        (-1, 5, 0),
        (False, 0, 0),
        (50, "40", 0),
        (50, math.nan, 0),
        (50, 40, math.inf),
        (12, 12, 2, -1),
        (12, 12, 0, 50, "kΩ"),
        (10**500, 0, 0),
    ],
)
def test_bad_impedance(args):
    with pytest.raises(ValueError):
        catalog.impedance(*args)


def test_two_way_only():
    for delay, expected in ((0.8, 80), (1.2, 120), (0.65, 65)):
        assert catalog.distance(2e8, delay)["meters"] == pytest.approx(expected)
    assert catalog.distance(1.6e8, 0.65)["meters"] == pytest.approx(52)
    for args, why in [
        ((None, 0.8), "speed"),
        ((2e8, None), "time"),
        ((2e8, 0.8, "multiple"), "echo"),
        ((2e8, 0.8, "swr"), "time"),
    ]:
        result = catalog.distance(*args)
        assert not result["meters"] and result["missing"] == why
    for args in [
        (0, 1),
        (3.1e8, 1),
        (2e8, 0),
        (2e8, -1),
        (2e8, math.inf),
        (1.9e8, True),
        (2e8, 1, "multiple?", "μs"),
        (2e8, 1, "single", "ms"),
    ]:
        with pytest.raises(ValueError):
            catalog.distance(*args)


@pytest.mark.parametrize("kind", ["impedance", "echo"])
def test_unseen_transfer_and_preflight(kind):
    seed = catalog.create(kind)
    assert catalog.preflight(kind, seed)
    seen = [seed]
    for _ in range(80):
        new = catalog.unseen(kind, seen)
        assert new not in seen and catalog.preflight(kind, new)
        seen.append(new)
    with pytest.raises(ValueError):
        catalog.preflight(kind, {**seed, "matched": True})
    with pytest.raises(ValueError):
        catalog.preflight(kind, {"r": 0, "x": 1, "z0": 75})
    with pytest.raises(ValueError):
        catalog.preflight("run_script", seed)


def test_complete_grade_split_no_double_credit():
    trial = {"r": 25, "x": -25}
    rows = catalog.grade("impedance", trial, {"direction": "positive", "match": True})
    assert [(r["skill_id"], r["correct"]) for r in rows] == [
        ("impedance.cancel", True),
        ("impedance.match", False),
    ]
    assert len({r["family"] for r in rows}) == 2
    assert "25" in rows[0]["question"] and "不匹配" in rows[1]["feedback"]
    assert catalog.grade("impedance", {"r": 50, "x": -25}, {"direction": "negative", "match": True})[1][
        "correct"
    ]
    with pytest.raises(ValueError):
        catalog.grade("impedance", trial, {"direction": "positive", "match": False, "score": 1})
    with pytest.raises(ValueError):
        catalog.grade("impedance", trial, {"direction": "positive", "match": "false"})
    pulse = {"speed": 200000000, "delay_us": 0.8}
    assert catalog.grade("echo", pulse, {"meters": 80.01})[0]["correct"]
    assert not catalog.grade("echo", pulse, {"meters": 160})[0]["correct"]
    assert catalog.grade("echo", pulse, {"meters": None})[0]["correct"] is False
    rows = catalog.grade("echo", {**pulse, "condition": "multiple"}, {"meters": 80, "missing": "time"})
    assert [r["skill_id"] for r in rows] == ["echo.distance", "echo.conditions"]
    assert rows[0]["correct"] and not rows[1]["correct"]
    assert catalog.grade("echo", {**pulse, "condition": "swr"}, {"meters": 80, "missing": "time"})[1][
        "correct"
    ]
    with pytest.raises(ValueError):
        catalog.grade("echo", pulse, {"meters": True})
