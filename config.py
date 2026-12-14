"""All names and tunables in one place."""
import os

# --- Viam resource names (must match your machine config) ---
CAMERA_NAME = "cam"
ARM_NAME = "arm"
DETECTOR_NAME = "mlmodel"
PERSON_CLASSES = {"person"}  # compared lowercase; effdet may say "Person"

# --- Connection (set in .env, never hard-code) ---
MACHINE_ADDRESS = os.environ.get("VIAM_MACHINE_ADDRESS", "")
API_KEY = os.environ.get("VIAM_API_KEY", "")
API_KEY_ID = os.environ.get("VIAM_API_KEY_ID", "")

# --- Detection filtering ---
MIN_CONFIDENCE = 0.5
LOOP_HZ = 5

# --- Mapping (camera pixels -> base yaw, degrees) ---
HOME_DEG = 0.0       # joint 0 angle when person is centered in frame
SWEEP_DEG = 90.0     # total yaw range covered by the full image width
SIGN = -1.0          # flip to +1 if the arm turns the wrong way
JOINT_LIMITS_DEG = (-150.0, 150.0)  # clamp range for the base joint
MIN_MOVE_DEG = 3.0   # ignore smaller changes so box jitter doesn't twitch the arm

# --- Behavior timing ---
ACQUIRE_FRAMES = 3     # consecutive frames needed to lock onto a person
LOST_GRACE_S = 1.0     # how long a person may vanish before we drop them
HOLD_S = 2.5           # how long to attend to a person
COOLDOWN_S = 3.0       # how long before re-greeting the same spot
SAME_PERSON_PX = 0.15  # normalized x distance counted as "same person"
TRACK_DX = 0.08        # while holding, follow a person who shifts more than this
IDLE_RETURN_S = 5.0    # nobody around this long -> arm returns home
MOVE_TIMEOUT_S = 5.0

# --- Idle dance ---
DANCE_ENABLED = True
DANCE_AFTER_S = 15.0   # arm is home and nobody has been seen this long -> dance
DANCE_STEP_S = 0.8     # pause between dance poses
# Each pose maps joint index -> absolute degrees. Joints the arm doesn't have
# are skipped, so this works on a 1-joint fake arm too. Poses are clamped to
# JOINT_LIMITS_DEG. Joint 0 is the base; 3-5 are wrist joints on a ur5e.
DANCE_MOVES = [
    {0: -35, 3: 30},
    {0: 35, 3: -30},
    {0: -35, 3: 30, 5: 60},
    {0: 35, 3: -30, 5: -60},
    {0: 0, 1: -20, 2: 20, 4: 40},
    {0: 0, 1: -20, 2: 20, 4: -40},
    {0: -60, 1: -10, 4: 0, 5: 0},
    {0: 60, 1: -10},
    {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0},
]
