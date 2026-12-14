import asyncio
from types import SimpleNamespace

import config
import greeter


class FakeArm:
    def __init__(self, fail=False, hang=False):
        self.joints = [0.0, 10.0, 20.0]
        self.fail, self.hang = fail, hang
        self.moves, self.stopped = [], False

    async def get_joint_positions(self):
        return SimpleNamespace(values=self.joints)

    async def move_to_joint_positions(self, positions):
        if self.fail:
            raise RuntimeError("unreachable")
        if self.hang:
            await asyncio.sleep(60)
        self.moves.append(list(positions.values))

    async def stop(self):
        self.stopped = True


def move(arm, deg):
    return asyncio.run(greeter.move_base(arm, deg))


def test_moves_only_the_base_joint():
    arm = FakeArm()
    assert move(arm, 30.0)
    assert arm.moves == [[30.0, 10.0, 20.0]]


def test_clamps_out_of_range_targets():
    arm = FakeArm()
    assert move(arm, 999.0)
    assert arm.moves[0][0] == config.JOINT_LIMITS_DEG[1]


def test_skips_tiny_moves():
    arm = FakeArm()
    assert move(arm, 1.0)
    assert arm.moves == []


def test_rejected_move_returns_false_and_stops():
    arm = FakeArm(fail=True)
    assert not move(arm, 30.0)
    assert arm.stopped


def test_hung_move_times_out(monkeypatch):
    monkeypatch.setattr(config, "MOVE_TIMEOUT_S", 0.05)
    arm = FakeArm(hang=True)
    assert not move(arm, 30.0)
    assert arm.stopped


# --- dance support ---

from behavior import Action


def perform(driver, action):
    return asyncio.run(driver.perform(action))


def test_joints_the_arm_does_not_have_are_skipped():
    arm = FakeArm()  # 3 joints
    assert asyncio.run(greeter.move_joints(arm, {0: 20.0, 5: 40.0}))
    assert arm.moves == [[20.0, 10.0, 20.0]]


def test_dance_pose_is_clamped():
    arm = FakeArm()
    asyncio.run(greeter.move_joints(arm, {1: 500.0}))
    assert arm.moves[0][1] == config.JOINT_LIMITS_DEG[1]


def test_next_goto_restores_the_pre_dance_pose():
    arm = FakeArm()
    driver = greeter.ArmDriver(arm)
    assert perform(driver, Action("dance", pose={0: 30.0, 1: 90.0, 2: -40.0}))
    arm.joints = list(arm.moves[-1])  # the arm is now where we sent it
    assert perform(driver, Action("goto", base_deg=-25.0))
    assert arm.moves[-1] == [-25.0, 10.0, 20.0]  # base to target, others restored
    assert driver.rest is None


def test_rest_is_kept_if_the_restoring_move_fails():
    arm = FakeArm()
    driver = greeter.ArmDriver(arm)
    perform(driver, Action("dance", pose={1: 90.0}))
    arm.joints = list(arm.moves[-1])
    arm.fail = True
    assert not perform(driver, Action("home", base_deg=0.0))
    assert driver.rest == [0.0, 10.0, 20.0]
