"""Greeter state machine. No Viam imports so it can be unit tested with fake input.

The loop calls update(people, now) once per tick. If that returns an Action,
the loop performs it and then reports back with move_finished(ok, now).

    IDLE ──(person seen ACQUIRE_FRAMES in a row)──> TURNING
    TURNING ──(move done)──> HOLDING      (move failed) ──> IDLE
    HOLDING ──(HOLD_S elapsed, or person gone > LOST_GRACE_S)──> COOLDOWN
    COOLDOWN ──(someone else appears)──> TURNING
    COOLDOWN ──(nobody new for COOLDOWN_S)──> IDLE, arm goes home
    IDLE (at home, nobody for DANCE_AFTER_S) ──> DANCING, one pose per step
    DANCING ──(a person is acquired)──> TURNING   (the dance is interrupted)
    DANCING ──(all poses done)──> IDLE, arm goes home

Detections carry no identity, so "the same person" means "within
SAME_PERSON_PX of the horizontal position we are attending to".
"""
from dataclasses import dataclass
from enum import Enum, auto

import config
import mapping
from mapping import Person


class State(Enum):
    IDLE = auto()
    TURNING = auto()
    HOLDING = auto()
    COOLDOWN = auto()
    DANCING = auto()


@dataclass
class Action:
    """What the loop should do. kind: 'goto' (base_deg), 'home' (base_deg),
    or 'dance' (pose: joint index -> degrees; one step of the dance)."""
    kind: str
    base_deg: float | None = None
    pose: dict[int, float] | None = None


class Behavior:
    def __init__(self, now: float = 0.0):
        self.state = State.IDLE
        self.target_x: float | None = None    # where we are looking, 0..1
        self.state_since = now
        self.seen_frames = 0                  # consecutive frames with a person (IDLE)
        self.last_seen = now                  # last time the target / any person was seen
        self.at_home = False                  # unknown at startup, so IDLE homes first
        self._pending: str | None = None      # kind of the action awaiting move_finished
        self.dance_i = 0                      # next dance pose to play
        self.next_step_at = 0.0               # earliest time for the next dance pose

    # -- helpers ---------------------------------------------------------
    def _enter(self, state: State, now: float) -> None:
        self.state = state
        self.state_since = now

    def _goto(self, person: Person) -> Action:
        self.target_x = person.x_norm
        self._pending = "goto"
        self.at_home = False
        return Action("goto", mapping.x_to_base_deg(person.x_norm))

    def _home(self) -> Action:
        self._pending = "home"
        return Action("home", config.HOME_DEG)

    def _nearest_to_target(self, people: list[Person]) -> Person | None:
        near = [p for p in people if abs(p.x_norm - self.target_x) <= config.SAME_PERSON_PX]
        return min(near, key=lambda p: abs(p.x_norm - self.target_x), default=None)

    def _others(self, people: list[Person]) -> list[Person]:
        return [p for p in people if abs(p.x_norm - self.target_x) > config.SAME_PERSON_PX]

    # -- main entry points -----------------------------------------------
    def update(self, people: list[Person], now: float) -> Action | None:
        if self._pending:
            return None  # a move is in flight; wait for move_finished

        if self.state is State.IDLE:
            return self._idle(people, now)
        if self.state is State.HOLDING:
            return self._holding(people, now)
        if self.state is State.COOLDOWN:
            return self._cooldown(people, now)
        if self.state is State.DANCING:
            return self._dancing(people, now)
        return None  # TURNING with no move in flight: nothing to do

    def _idle(self, people, now):
        if people:
            self.last_seen = now
            self.seen_frames += 1
            if self.seen_frames >= config.ACQUIRE_FRAMES:
                self.seen_frames = 0
                self._enter(State.TURNING, now)
                return self._goto(mapping.pick_target(people))
            return None
        self.seen_frames = 0  # acquisition needs consecutive frames
        quiet_s = now - self.last_seen
        if not self.at_home:
            if quiet_s >= config.IDLE_RETURN_S:
                return self._home()
        elif config.DANCE_ENABLED and quiet_s >= config.DANCE_AFTER_S:
            self._enter(State.DANCING, now)
            self.dance_i = 0
            self.next_step_at = now
            return self._dancing(people, now)
        return None

    def _dancing(self, people, now):
        if people:
            # Same flicker rule as IDLE: a person must persist before we stop dancing.
            self.seen_frames += 1
            if self.seen_frames >= config.ACQUIRE_FRAMES:
                self.seen_frames = 0
                self._enter(State.TURNING, now)
                return self._goto(mapping.pick_target(people))
            return None
        self.seen_frames = 0
        if now < self.next_step_at:
            return None
        if self.dance_i < len(config.DANCE_MOVES):
            pose = config.DANCE_MOVES[self.dance_i]
            self.dance_i += 1
            self.next_step_at = now + config.DANCE_STEP_S
            self._pending = "dance"
            self.at_home = False
            return Action("dance", pose=pose)
        self._enter(State.IDLE, now)
        self.last_seen = now  # wait a full DANCE_AFTER_S before dancing again
        return self._home()

    def _holding(self, people, now):
        match = self._nearest_to_target(people)
        if match:
            self.last_seen = now
            if abs(match.x_norm - self.target_x) > config.TRACK_DX:
                return self._goto(match)  # they shifted; follow a little
        elif now - self.last_seen > config.LOST_GRACE_S:
            self._enter(State.COOLDOWN, now)  # they walked off
            return None
        if now - self.state_since >= config.HOLD_S:
            self._enter(State.COOLDOWN, now)
        return None

    def _cooldown(self, people, now):
        others = self._others(people)
        if others:
            self._enter(State.TURNING, now)
            return self._goto(mapping.pick_target(others))
        if now - self.state_since >= config.COOLDOWN_S:
            self._enter(State.IDLE, now)
            self.last_seen = now
            return self._home()
        return None

    def move_finished(self, ok: bool, now: float) -> None:
        """The loop reports the result of the action update() returned."""
        kind, self._pending = self._pending, None
        if kind == "home":
            self.at_home = ok
            return
        if kind == "dance":
            if not ok:  # abandon the dance; IDLE will bring the arm home
                self.seen_frames = 0
                self.last_seen = now
                self._enter(State.IDLE, now)
            return
        if not ok:
            # Unreachable pose, timeout, or arm error: give up on this person
            # and let IDLE bring the arm home, instead of retrying forever.
            self.at_home = False
            self.seen_frames = 0
            self.last_seen = now
            self._enter(State.IDLE, now)
        elif self.state is State.TURNING:
            self._enter(State.HOLDING, now)
            self.last_seen = now
