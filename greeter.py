"""Greeter control loop. Run: python greeter.py

Each tick: detect people -> Behavior.update() -> optionally move the arm
-> Behavior.move_finished(). All decisions live in behavior.py.
"""
import asyncio
import logging
import math
import time

from viam.components.arm import Arm, JointPositions
from viam.components.camera import Camera
from viam.robot.client import RobotClient
from viam.services.vision import VisionClient

import config
import mapping
from behavior import Behavior

log = logging.getLogger("greeter")


async def connect() -> RobotClient:
    opts = RobotClient.Options.with_api_key(
        api_key=config.API_KEY, api_key_id=config.API_KEY_ID
    )
    return await RobotClient.at_address(config.MACHINE_ADDRESS, opts)


async def move_joints(arm: Arm, targets: dict[int, float]) -> bool:
    """Move the given joints (index -> degrees), keeping the rest. Targets are
    clamped to the joint limits and joints the arm doesn't have are skipped.
    Returns False on failure instead of raising, so a bad move never ends the
    control loop.
    """
    if not all(math.isfinite(d) for d in targets.values()):
        log.warning("ignoring non-finite target: %s", targets)
        return False
    try:
        current = list((await arm.get_joint_positions()).values)
        new = list(current)
        for i, deg in targets.items():
            if i < len(new):
                new[i] = mapping.clamp(deg, *config.JOINT_LIMITS_DEG)
        if max(abs(a - b) for a, b in zip(current, new)) < config.MIN_MOVE_DEG:
            return True
        await asyncio.wait_for(
            arm.move_to_joint_positions(JointPositions(values=new)),
            config.MOVE_TIMEOUT_S,
        )
        return True
    except Exception:
        log.exception("move to %s failed", targets)
        try:
            # A timeout only stops us waiting; tell the arm to stop moving too.
            await asyncio.wait_for(arm.stop(), config.MOVE_TIMEOUT_S)
        except Exception:
            log.exception("stop failed")
        return False


async def move_base(arm: Arm, deg: float) -> bool:
    return await move_joints(arm, {0: deg})


class ArmDriver:
    """Turns behavior Actions into arm moves. Remembers the pose the arm was in
    before it started dancing, so the next goto/home also puts the other joints
    back, not just the base."""

    def __init__(self, arm: Arm):
        self.arm = arm
        self.rest: list[float] | None = None

    async def perform(self, action) -> bool:
        if action.kind == "dance":
            if self.rest is None:
                try:
                    self.rest = list((await self.arm.get_joint_positions()).values)
                except Exception:
                    log.exception("couldn't read joints before dancing")
                    return False
            return await move_joints(self.arm, action.pose)
        targets = dict(enumerate(self.rest)) if self.rest else {}
        targets[0] = action.base_deg
        ok = await move_joints(self.arm, targets)
        if ok:
            self.rest = None
        return ok


async def image_size(camera: Camera) -> tuple[int, int]:
    images, _ = await camera.get_images()
    width, height = images[0].width, images[0].height
    if not width or not height:
        raise RuntimeError(f"can't read image size from {images[0].mime_type}")
    return width, height


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    robot = await connect()
    try:
        detector = VisionClient.from_robot(robot, config.DETECTOR_NAME)
        camera = Camera.from_robot(robot, config.CAMERA_NAME)
        arm = Arm.from_robot(robot, config.ARM_NAME)
        size = None  # read inside the loop so a camera hiccup is retried
        behavior = Behavior(time.monotonic())
        driver = ArmDriver(arm)

        while True:
            tick = time.monotonic()
            try:
                size = size or await image_size(camera)
                dets = await detector.get_detections_from_camera(config.CAMERA_NAME)
                people = mapping.to_people(dets, *size)
                action = behavior.update(people, time.monotonic())
                if action:
                    log.info("%s -> %s", behavior.state.name, action.kind)
                    ok = await driver.perform(action)
                    behavior.move_finished(ok, time.monotonic())
                    log.info("move %s, now %s", "ok" if ok else "FAILED",
                             behavior.state.name)
            except Exception:
                log.exception("tick failed; continuing")
                await asyncio.sleep(1.0)
            await asyncio.sleep(max(0.0, 1 / config.LOOP_HZ - (time.monotonic() - tick)))
    finally:
        await robot.close()


if __name__ == "__main__":
    asyncio.run(main())
