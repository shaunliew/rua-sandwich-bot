"""Replay hand-taught side grasps (taught.json) and stack pieces on the plate.
usage: burger.py pick NAME | place LAYER_Z_MM [TILT] | photo TAG
NAME is patty / lettuce / topbun (uses NAME_start and NAME_grab)."""
import json, math, pathlib, subprocess, sys
from polar import ROLL_FIXED_FINGER_DOWN, SHOULDER_X_MM, pose
from pv import R, axes, preview

S = pathlib.Path(__file__).parent
TAUGHT = json.loads((S / "taught.json").read_text())
PLATE_R_MM, PLATE_THETA_DEG = 215.0, 0.0  # taught grips hold the near edge, so the piece centre is ~4 cm ahead of the tool
SAFE_Z_MM = 125.0
GRIP_MIN, GRIP_MAX = 0.03, 0.20  # closed-on-a-piece opening; ~0.24 was a cup rim, ~0.012 nothing


def state():
    out = subprocess.run([R, "state"], capture_output=True, text=True, check=True).stdout
    return json.loads(out)["arms"][0]


def polar_of(p):
    x, y, z = p["position_mm"]
    return (math.hypot(x - SHOULDER_X_MM, y), math.degrees(math.atan2(y, x - SHOULDER_X_MM)), z,
            math.degrees(math.asin(-p["approach"][2])))


def solve(r, theta, z, tilt):
    """Position, approach and the jaw yaw that puts the fixed finger straight below (wrist roll ~2.4 deg)."""
    pos, a, _ = pose(r, theta, z, tilt)
    ps, as_ = ",".join(f"{v:.1f}" for v in pos), ",".join(f"{v:.4f}" for v in a)
    yaw, pp = 250.0, {}
    for _ in range(4):  # roll follows yaw one-for-one; repeat because some yaw ranges are out of the wrist's reach
        pp = preview(ps, as_, f"{yaw:.1f}")["outcome"].get("pose", {})
        err = ROLL_FIXED_FINGER_DOWN - pp["joints_degrees"][4]
        if abs(err) < 1:
            break
        yaw = (yaw + err) % 360
    return ps, as_, yaw, pp


def move(r, theta, z_cmd, tilt, speed):
    ps, as_, yaw, pp = solve(r, theta, z_cmd, tilt)
    k, t = math.radians(tilt), math.radians(theta)
    want = (-math.sin(k) * math.cos(t), -math.sin(k) * math.sin(t), -math.cos(k))
    cx = axes(pp["quaternion"])[0]
    if sum(cx[i] * want[i] for i in range(3)) < 0.97 or (pp.get("position_error_mm") or 0) > 4 \
            or (pp.get("orientation_error_degrees") or 0) > 3:
        raise SystemExit(f"REFUSED: preview not clean for r={r} theta={theta} z={z_cmd} tilt={tilt}: {pp}")
    out = subprocess.run([R, "move-pose", "arm", "--position-mm", ps, "--approach", as_, "--jaw-yaw-degrees",
                          f"{yaw:.1f}", "--speed-degrees-per-second", str(speed)], capture_output=True, text=True)
    if not out.stdout:
        raise SystemExit(f"MOVE FAILED: {out.stderr[:300]}")
    return json.loads(out.stdout)["achieved"]["position_mm"]


def clean(r, theta, z, tilt):
    """True when the pose previews reachable with the jaws closing vertically."""
    pp = solve(r, theta, z, tilt)[3]
    return (pp.get("position_error_mm") or 0) < 3 and (pp.get("orientation_error_degrees") or 0) < 2 \
        and abs(ROLL_FIXED_FINGER_DOWN - pp["joints_degrees"][4]) < 5


def goto(r, theta, z, tilt, speed=6, exact=True):
    """Move, then correct the commanded height once for the arm's droop."""
    got = move(r, theta, z, tilt, speed)
    z_cmd = z
    for _ in range(3):  # the arm droops more the further it reaches; nudge the command until the height is right
        if not exact or abs(got[2] - z) <= 1.5:
            break
        z_cmd += z - got[2]
        got = move(r, theta, z_cmd, tilt, min(speed, 3))
    print(f"  at r={r:.0f} th={theta:.1f} z={got[2]:.1f} (want {z:.1f}) tilt={tilt:.0f}")
    return got


def gripper(opening):
    subprocess.run([R, "gripper", "arm", str(opening)], capture_output=True, text=True)
    return state()["gripper_opening"]


# Flatter, deeper grabs where the taught one only caught the piece with the fingertip: name -> (r, z, tilt)
# name -> (r, z, tilt, start_r); start_r None keeps the taught start (needed when the piece is close to the robot)
GRAB_OVERRIDE = {"patty": (336.0, 65.0, 12.0, 245.0), "lettuce": (338.0, 64.0, 12.0, 245.0), "topbun": (285.0, 65.0, 12.0, None)}
THETA_OFFSET_DEG = {"lettuce": -3.0, "topbun": -2.5}  # negative = further right; the taught lettuce line poked the left cup
UNDER_MM = 6.0  # slide in this far below the grab height, then lift to touch before closing


def pick(name):
    rs, ths, zs, ks = polar_of(TAUGHT[f"{name}_start"])
    rg, thg, zg, kg = polar_of(TAUGHT[f"{name}_grab"])
    ths, thg = ths + THETA_OFFSET_DEG.get(name, 0.0), thg + THETA_OFFSET_DEG.get(name, 0.0)
    if name in GRAB_OVERRIDE:
        rg, zg, kg, start_r = GRAB_OVERRIDE[name]
        zg_in = zg - UNDER_MM
        if start_r is not None:
            rs, zs, ks = max(rs, start_r), zg_in, kg
    else:
        zg_in = zg
    print(f"pick {name}: start r={rs:.0f} th={ths:.1f} z={zs:.0f} tilt={ks:.0f} -> grab r={rg:.0f} th={thg:.1f} z={zg:.0f} tilt={kg:.0f}")
    gripper(1)
    line = lambda f: (rs + f * (rg - rs), ths + f * (thg - ths), zs + f * (zg_in - zs), ks + f * (kg - ks))
    f0 = next(f for f in (0, 0.1, 0.2, 0.3, 0.4, 0.5) if clean(*line(f)))  # first reachable point on the taught line
    goto(max(line(f0)[0] - 5, 200), ths, SAFE_Z_MM, 30, speed=10, exact=False)
    for f in (f0, f0 + (1 - f0) / 3, f0 + 2 * (1 - f0) / 3, 1.0):  # slide in along the taught line
        goto(*line(f), speed=6 if f == f0 else 4)
    if zg_in != zg:
        goto(rg, thg, zg, kg, speed=3)  # lift until the piece rests on the lower finger
    o = gripper(0)
    print(f"  grip opening {o}")
    if not GRIP_MIN < o < GRIP_MAX:
        raise SystemExit(f"BAD GRIP on {name}: opening {o}, expected {GRIP_MIN}-{GRIP_MAX}")
    goto(rg, thg, zg + 45, kg, speed=2, exact=False)  # straight up first, slowly, so the piece is not dragged across the cups
    goto(rg - 45, thg, SAFE_Z_MM, kg, speed=4, exact=False)
    print(f"  lifted, opening {state()['gripper_opening']}")


def place(release_z, tilt=45.0, r=None):
    """Tip the piece nose-down onto the plate, open, then pull the finger back out from under it."""
    r = PLATE_R_MM if r is None else r
    goto(225, PLATE_THETA_DEG, SAFE_Z_MM, 30, speed=6, exact=False)
    goto(r, PLATE_THETA_DEG, release_z + 30, tilt, speed=4, exact=False)
    goto(r, PLATE_THETA_DEG, release_z, tilt, speed=3)
    print(f"  before release opening {state()['gripper_opening']}")
    gripper(1)
    k = math.radians(tilt)
    for d in (15, 40):  # withdraw along the finger axis so the piece slides off instead of being dragged
        goto(r - d * math.cos(k), PLATE_THETA_DEG, release_z + d * math.sin(k), tilt, speed=3, exact=False)
    goto(205, PLATE_THETA_DEG, 115, 35, speed=8, exact=False)


# Release pose per piece: (r, z, tilt). Found by trial and by steering on 2026-11-29.
RELEASE = {"bottombun": (215.0, 34.0, 45.0), "patty": (238.0, 50.0, 45.0), "lettuce": (190.0, 65.0, 45.0), "topbun": (185.0, 70.0, 45.0)}  # plate X at theta 0 (new plate)


def release(name):
    """Tip the piece nose-down over the stack, open in steps, then pull the finger back along its own line."""
    r, z, tilt = RELEASE[name]
    goto(225, PLATE_THETA_DEG, SAFE_Z_MM, 30, speed=6, exact=False)
    goto(r, PLATE_THETA_DEG, z + 30, tilt, speed=4, exact=False)
    goto(r, PLATE_THETA_DEG, z, tilt, speed=3)
    for o in (0.25, 0.4, 0.6, 1.0):
        gripper(o)
    k = math.radians(tilt)
    for d in (12, 30):
        rr, zz = r - d * math.cos(k), z + d * math.sin(k)
        if clean(rr, PLATE_THETA_DEG, zz, tilt):
            goto(rr, PLATE_THETA_DEG, zz, tilt, speed=3, exact=False)
    goto(205, PLATE_THETA_DEG, 115, 35, speed=8, exact=False)


if __name__ == "__main__":
    if sys.argv[1] == "pick":
        pick(sys.argv[2])
    elif sys.argv[1] == "place":
        place(float(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 45.0, float(sys.argv[4]) if len(sys.argv) > 4 else None)
    elif sys.argv[1] == "do":  # pick and release each named piece in order
        for n in sys.argv[2:]:
            pick(n)
            release(n)
            subprocess.run([str(S / "snap"), f"run_{n}"])
    elif sys.argv[1] == "show":
        for n, p in TAUGHT.items():
            print(n, [round(v, 1) for v in polar_of(p)])
