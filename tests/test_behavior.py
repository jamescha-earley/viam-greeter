import pytest

import config
from behavior import Behavior, State
from mapping import Person


def person(x=0.5, area=0.2):
    return Person(x_norm=x, area_norm=area, confidence=0.9)


class Sim:
    """Drives Behavior with a fake clock and a fake arm that always succeeds
    unless told otherwise."""

    def __init__(self):
        self.t = 0.0
        self.b = Behavior(self.t)
        self.b.at_home = True  # skip the startup homing move
        self.actions = []

    def tick(self, people, dt=0.2, ok=True):
        self.t += dt
        action = self.b.update(people, self.t)
        if action:
            self.actions.append(action)
            self.b.move_finished(ok, self.t)
        return action

    def run(self, people, seconds):
        for _ in range(round(seconds / 0.2)):
            self.tick(people)

    def acquire(self, x=0.5):
        for _ in range(config.ACQUIRE_FRAMES):
            self.tick([person(x)])


def test_no_move_until_acquire_frames_in_a_row():
    s = Sim()
    for _ in range(config.ACQUIRE_FRAMES - 1):
        assert s.tick([person()]) is None
    assert s.b.state is State.IDLE
    assert s.tick([person()]).kind == "goto"
    assert s.b.state is State.HOLDING


def test_flicker_in_idle_does_not_trigger_a_move():
    s = Sim()
    for _ in range(10):
        s.tick([person()])
        if s.actions:
            break
        s.tick([])  # a gap every other frame: never 3 in a row
    assert s.actions == []


def test_one_frame_dropout_while_holding_is_ignored():
    s = Sim()
    s.acquire()
    s.tick([])
    s.tick([person()])
    assert s.b.state is State.HOLDING


def test_person_gone_longer_than_grace_ends_hold_early():
    s = Sim()
    s.acquire()
    s.run([], config.LOST_GRACE_S + 0.6)
    assert s.b.state is State.COOLDOWN


def test_hold_ends_after_hold_s_with_person_still_there():
    s = Sim()
    s.acquire()
    s.run([person()], config.HOLD_S - 0.4)
    assert s.b.state is State.HOLDING
    s.run([person()], 0.8)
    assert s.b.state is State.COOLDOWN


def test_moves_on_to_a_new_person_in_cooldown():
    s = Sim()
    s.acquire(x=0.2)
    s.run([person(0.2)], config.HOLD_S + 0.4)
    assert s.b.state is State.COOLDOWN
    action = s.tick([person(0.2), person(0.8)])
    assert action.kind == "goto"
    assert s.b.target_x == pytest.approx(0.8)


def test_same_person_is_not_greeted_again_during_cooldown():
    s = Sim()
    s.acquire(x=0.5)
    s.run([person(0.5)], config.HOLD_S + 0.4)
    n = len(s.actions)
    s.run([person(0.52)], config.COOLDOWN_S - 0.6)
    assert len(s.actions) == n


def test_cooldown_without_anyone_goes_home_then_idle():
    s = Sim()
    s.acquire()
    s.run([], config.LOST_GRACE_S + 0.6)
    s.run([], config.COOLDOWN_S + 0.4)
    assert s.actions[-1].kind == "home"
    assert s.b.state is State.IDLE
    assert s.b.at_home


def test_failed_move_returns_to_idle_and_later_goes_home():
    s = Sim()
    for _ in range(config.ACQUIRE_FRAMES):
        s.tick([person(0.9)], ok=False)
    assert s.b.state is State.IDLE
    assert not s.b.at_home
    s.run([], config.IDLE_RETURN_S + 0.6)
    assert s.actions[-1].kind == "home"
    assert s.b.at_home


def test_nothing_happens_while_a_move_is_in_flight():
    b = Behavior(0.0)
    b.at_home = True
    for i in range(config.ACQUIRE_FRAMES):
        action = b.update([person()], i * 0.2)
    assert action.kind == "goto"
    assert b.update([person()], 1.0) is None  # move_finished not called yet


def test_startup_homes_after_idle_return_s():
    s = Sim()
    s.b.at_home = False
    s.run([], config.IDLE_RETURN_S + 0.6)
    assert [a.kind for a in s.actions] == ["home"]


def test_follows_a_person_who_shifts_while_holding():
    s = Sim()
    s.acquire(x=0.5)
    n = len(s.actions)
    s.tick([person(0.5 + config.TRACK_DX + 0.03)])
    assert len(s.actions) == n + 1
    assert s.b.state is State.HOLDING


# --- idle dance ---

def start_dance(s):
    s.run([], config.DANCE_AFTER_S + 0.6)


def test_dances_after_being_idle_at_home():
    s = Sim()
    start_dance(s)
    assert s.b.state is State.DANCING
    assert s.actions[0].kind == "dance"
    assert s.actions[0].pose == config.DANCE_MOVES[0]


def test_does_not_dance_when_disabled(monkeypatch):
    monkeypatch.setattr(config, "DANCE_ENABLED", False)
    s = Sim()
    start_dance(s)
    assert s.actions == []


def test_does_not_dance_before_the_arm_is_home():
    s = Sim()
    s.b.at_home = False
    s.run([], config.IDLE_RETURN_S + 0.4)  # homes, but not yet dancing
    assert [a.kind for a in s.actions] == ["home"]


def test_dance_steps_are_spaced_by_step_s():
    s2 = Sim()
    times = []
    for _ in range(round((config.DANCE_AFTER_S + 5) / 0.2)):
        if s2.tick([]) and s2.actions[-1].kind == "dance":
            times.append(s2.t)
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert gaps and all(g >= config.DANCE_STEP_S - 1e-6 for g in gaps)


def test_dance_plays_every_pose_then_goes_home_and_waits_before_repeating():
    s = Sim()
    start_dance(s)
    s.run([], (len(config.DANCE_MOVES) + 1) * config.DANCE_STEP_S + 1.0)
    poses = [a.pose for a in s.actions if a.kind == "dance"]
    assert poses == config.DANCE_MOVES
    assert s.actions[-1].kind == "home"
    assert s.b.state is State.IDLE and s.b.at_home
    s.run([], config.DANCE_AFTER_S - 1.0)
    assert s.b.state is State.IDLE  # not dancing again yet


def test_person_interrupts_the_dance():
    s = Sim()
    start_dance(s)
    n = len(s.actions)
    for _ in range(config.ACQUIRE_FRAMES):
        s.tick([person(0.7)])
    assert s.actions[-1].kind == "goto"
    assert s.b.state is State.HOLDING
    assert len(s.actions) == n + 1


def test_one_frame_flicker_does_not_stop_the_dance():
    s = Sim()
    start_dance(s)
    s.tick([person()])
    assert s.b.state is State.DANCING


def test_failed_dance_step_aborts_to_idle_and_then_homes():
    s = Sim()
    s.t += config.DANCE_AFTER_S + 0.6
    s.tick([], ok=False)
    assert s.b.state is State.IDLE
    s.run([], config.IDLE_RETURN_S + 0.6)
    assert s.actions[-1].kind == "home"
