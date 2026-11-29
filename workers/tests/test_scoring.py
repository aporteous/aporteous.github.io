import pytest
from ava_core.funnel import FunnelStage
from ava_workers import scoring


def test_weights_sum_to_one() -> None:
    assert sum(scoring.STAGE_WEIGHTS.values()) == pytest.approx(1)
    assert sum(scoring.BUILD_SIGNAL_WEIGHTS.values()) == pytest.approx(1)
    assert set(scoring.STAGE_WEIGHTS) == set(FunnelStage)


def test_wilson_bounds() -> None:
    low, high = scoring.wilson(5, 10)
    assert 0 < low < 50 < high < 100
    assert scoring.wilson(0, 0) == (0.0, 0.0)
    assert scoring.wilson(10, 10)[1] == 100.0


def test_proportion_and_mean() -> None:
    s = scoring.proportion_score([True, False, True, True])
    assert s.value == 75.0 and s.n == 4
    m = scoring.mean_score([0.5, 1.0])
    assert m.value == 75.0 and m.ci_low is not None and m.ci_low <= 75.0 <= (m.ci_high or 0)
    assert scoring.mean_score([]).n == 0


def test_shortlist_value() -> None:
    assert scoring.shortlist_value(None, 5) == 0
    assert scoring.shortlist_value(1, 5) == 1
    assert scoring.shortlist_value(5, 5) == 0.5
    assert scoring.shortlist_value(1, 1) == 1


def test_build_score_clamps() -> None:
    perfect = dict.fromkeys(scoring.BUILD_SIGNAL_WEIGHTS, 1.0)
    assert scoring.build_score(perfect).value == 100
    assert scoring.build_score(dict.fromkeys(perfect, 5.0)).value == 100
    assert scoring.build_score({}).value == 0


def test_overall_renormalises_missing_stages() -> None:
    only = {FunnelStage.SELECT: 40.0}
    assert scoring.overall_score(only).value == 40.0
    both = {FunnelStage.SELECT: 40.0, FunnelStage.SHORTLIST: 80.0}
    assert scoring.overall_score(both).value == 60.0
    assert scoring.funnel_conversion(both) == 32.0
