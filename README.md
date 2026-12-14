# Greeter

A simulated robot arm for a trade show booth. It turns toward people it sees on
a webcam, stays on them for a moment and then moves on. It dances when the booth
is empty.

It uses the Viam Python SDK, a `fake` UR5e arm, a laptop webcam and an
EfficientDet-COCO detector.

## Demo

![The arm moving in Viam's 3D scene](docs/demo.gif)

The arm in Viam's 3D scene, sped up 3x. [Full speed video](docs/demo.mp4)

## Setup

You need Python 3 (I used 3.15), `viam-server` and a Viam account.

### Machine config

| Name | Type | Model | Settings |
|---|---|---|---|
| `cam` | camera | `webcam` | defaults |
| `arm` | arm | `fake` | `{"arm-model": "ur5e"}`, frame with parent `world` |
| `effdet` | ML model service | TFLite CPU | EfficientDet-COCO (`viam-labs`) |
| `mlmodel` | vision service | `mlmodel` | `{"mlmodel_name": "effdet"}` |

The names must match `config.py`. The frame makes the arm show up in the 3D
scene.

### Run

Start the machine:

```bash
viam-server -config <your machine's config file>
```

In another terminal:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill in machine address, API key, key ID
set -a; source .env; set +a
python greeter.py
```

Tests run without a robot or camera:

```bash
python -m pytest
```

## Code

Up to 5 times a second, the loop detects people, asks the state machine what to
do, moves the arm and reports the result back.

| File | Contents |
|---|---|
| `greeter.py` | connection, loop, arm moves |
| `behavior.py` | state machine, no Viam imports |
| `mapping.py` | detections to people to base angle |
| `config.py` | resource names and tunables |

## Camera position

I assume the camera sits directly above the arm's base and faces the arm's zero
heading. In reality it is my laptop webcam on a desk. It does not move with the
arm.

## Mapping

```
x_norm   = box center x / image width
base_deg = HOME_DEG + SIGN * (x_norm - 0.5) * SWEEP_DEG    (then clamped)
```

The base joint turns toward the person across a 90 degree sweep. I ignore box
height and vertical position. If there are several people, the arm picks the
largest box as a rough guess at who is closest.

The angle is absolute because the camera is fixed. Turning the arm never brings
the person closer to the center of the image, so a controller that nudged by the
error would keep turning until it hit a limit.

A linear mapping is predictable and easy to explain. With a calibrated camera I
would use `atan((x - cx) / fx)`.

## Behavior

```
IDLE     --(person in 3 frames in a row)-->           TURNING
TURNING  --(move done)-->                             HOLDING
TURNING  --(move failed)-->                           IDLE
HOLDING  --(2.5 s passed, or person gone over 1 s)--> COOLDOWN
COOLDOWN --(someone else appears)-->                  TURNING
COOLDOWN --(nobody new for 3 s)-->                    IDLE (arm goes home)
IDLE     --(home, nobody for 15 s)-->                 DANCING
DANCING  --(person in 3 frames in a row)-->           TURNING
DANCING  --(dance finished)-->                        IDLE (arm goes home)
```

Requiring 3 frames stops a flickering detection from moving the arm, and the 1 s
grace period keeps a dropout from ending a hold. While holding, the arm follows
a person who shifts sideways. Someone more than 15% of the image width away
counts as a new person.

Detections have no identity, so two people who swap places look like one.
Someone who stands still gets greeted again after a while.

## Failure handling

- Angles are clamped to the joint limits before they are sent. A NaN position
  maps to home.
- A move times out after 5 s. The loop logs it, stops the arm and goes back to
  IDLE.
- Errors from the detector, camera or arm are logged, and the loop retries after
  1 s.
- Changes under 3 degrees are ignored to stop jitter.
- I have not tested recovery from a dropped machine connection.

## On a real arm

- Limit speed and acceleration.
- Add collision bounds and an e-stop, and never move while a person is within
  reach.
- Turn the dance off unless its poses are checked for collisions. The fake arm
  does not check.
- Calibrate the camera and measure where it is. Depth would help find the
  closest person.
- Track people across frames.
- Reconnect automatically and run under a supervisor.

## Lessons

- With a fixed camera, map the image to a position. There is no feedback to
  servo on.
- Much of the behavior work was handling noisy detections.
- A state machine without Viam imports can be tested with a fake clock.

## Problems I hit

- `VIAM_API_KEY_ID` was empty because I had not loaded `.env` in that terminal.
- My vision service was named `mlmodel`, and the code looked for
  `people_detector`.
- The arm moved but did not appear in the 3D scene until I added a frame.

## Viam feedback

- Services were hard to find. They are under "Blocks".
- The arm search lists several fake and simulated arms, and I could not tell
  which to pick.
- The app could say that a component is missing from the 3D scene because it has
  no frame.
- The TFLite module's startup `INFO` message is logged at `error` level because
  it goes to stderr.
- The 3D scene warned that the arm's readings did not fit its kinematics. The
  values looked valid and I did not find the cause.

## Tools

I built this with help from Claude Code.
