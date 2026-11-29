import pytest

from sandwich_bot.calibrate import compute_gripper_thresholds, round_xy


def test_compute_gripper_thresholds():
    open_min, empty_thresh = compute_gripper_thresholds(0.95, 0.04, 0.24)
    assert empty_thresh == pytest.approx(0.14)
    assert open_min == pytest.approx(0.76)
    assert 0.04 < empty_thresh < 0.24 < open_min < 0.95


def test_compute_gripper_thresholds_rejects_bad_order():
    with pytest.raises(ValueError):
        compute_gripper_thresholds(0.9, 0.3, 0.2)
    with pytest.raises(ValueError):
        compute_gripper_thresholds(0.2, 0.05, 0.3)


def test_round_xy():
    assert round_xy((0.123456, -0.098765, 0.05)) == [0.1235, -0.0988]
