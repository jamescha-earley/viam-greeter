"""Detection in image -> arm command. Pure functions, no Viam imports."""
import math
from dataclasses import dataclass

import config


@dataclass
class Person:
    """A detection reduced to what the behavior needs."""
    x_norm: float  # horizontal center, 0.0 (left) to 1.0 (right)
    area_norm: float  # box area / image area, used to pick the closest person
    confidence: float


def to_people(detections, img_w: int, img_h: int) -> list[Person]:
    """Filter raw Viam detections to confident people and normalize them."""
    if img_w <= 0 or img_h <= 0:
        raise ValueError(f"bad image size: {img_w}x{img_h}")
    people = []
    for d in detections:
        if d.class_name.lower() not in config.PERSON_CLASSES:
            continue
        if d.confidence < config.MIN_CONFIDENCE:
            continue
        # Detectors can return boxes that spill past the frame edges.
        x_min, x_max = clamp(d.x_min, 0, img_w), clamp(d.x_max, 0, img_w)
        y_min, y_max = clamp(d.y_min, 0, img_h), clamp(d.y_max, 0, img_h)
        if x_max <= x_min or y_max <= y_min:
            continue
        people.append(Person(
            x_norm=(x_min + x_max) / 2 / img_w,
            area_norm=(x_max - x_min) * (y_max - y_min) / (img_w * img_h),
            confidence=d.confidence,
        ))
    return people


def pick_target(people: list[Person]) -> Person | None:
    """Choose who to greet: the largest box, assumed to be the closest person."""
    return max(people, key=lambda p: p.area_norm, default=None)


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def x_to_base_deg(x_norm: float) -> float:
    """Absolute mapping: image x -> base yaw. The camera is fixed, so this is
    NOT an incremental correction.
    """
    if not math.isfinite(x_norm):
        return config.HOME_DEG  # clamp() would turn NaN into a joint limit
    offset = clamp(x_norm, 0.0, 1.0) - 0.5
    deg = config.HOME_DEG + config.SIGN * offset * config.SWEEP_DEG
    return clamp(deg, *config.JOINT_LIMITS_DEG)
