from types import SimpleNamespace

import pytest

import config
import mapping


def det(name="person", conf=0.9, box=(0, 0, 100, 200)):
    x_min, y_min, x_max, y_max = box
    return SimpleNamespace(class_name=name, confidence=conf, x_min=x_min,
                           y_min=y_min, x_max=x_max, y_max=y_max)


def test_center_maps_to_home():
    assert mapping.x_to_base_deg(0.5) == pytest.approx(config.HOME_DEG)


def test_edges_cover_the_sweep_in_the_direction_of_sign():
    half = config.SIGN * config.SWEEP_DEG / 2
    assert mapping.x_to_base_deg(0.0) == pytest.approx(config.HOME_DEG - half)
    assert mapping.x_to_base_deg(1.0) == pytest.approx(config.HOME_DEG + half)


def test_result_is_clamped_to_joint_limits(monkeypatch):
    monkeypatch.setattr(config, "JOINT_LIMITS_DEG", (-10.0, 10.0))
    assert abs(mapping.x_to_base_deg(0.0)) == pytest.approx(10.0)
    assert abs(mapping.x_to_base_deg(1.0)) == pytest.approx(10.0)


def test_nan_goes_home():
    assert mapping.x_to_base_deg(float("nan")) == config.HOME_DEG


def test_filters_non_people_and_low_confidence():
    dets = [det("chair"), det(conf=0.1), det("Person")]
    assert len(mapping.to_people(dets, 640, 480)) == 1


def test_normalizes_and_trims_boxes_to_the_frame():
    [p] = mapping.to_people([det(box=(540, 0, 740, 480))], 640, 480)
    assert p.x_norm == pytest.approx(590 / 640)
    assert p.area_norm == pytest.approx(100 / 640)


def test_drops_empty_boxes():
    assert mapping.to_people([det(box=(700, 0, 800, 100))], 640, 480) == []


def test_picks_largest_person():
    near, far = det(box=(0, 0, 300, 400)), det(box=(400, 0, 450, 100))
    people = mapping.to_people([far, near], 640, 480)
    assert mapping.pick_target(people).area_norm == max(p.area_norm for p in people)
    assert mapping.pick_target([]) is None
