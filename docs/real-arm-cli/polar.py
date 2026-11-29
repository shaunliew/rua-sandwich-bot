"""Side-grasp pose in polar coords about the shoulder axis. Jaws close vertically, fixed finger down.
usage: polar.py R_MM THETA_DEG Z_MM [--tilt 10] [--go] [--speed 25]
Without --go it only previews (nothing moves)."""
import argparse, json, math, subprocess
from pv import R, axes, preview

ROLL_FIXED_FINGER_DOWN = 2.4  # wrist_roll (deg) measured when jaws close vertically
SHOULDER_X_MM = 38.8  # shoulder_pan axis position from `state`

def pose(r, theta_deg, z, tilt_deg):
    t, k = math.radians(theta_deg), math.radians(tilt_deg)
    a = (math.cos(t) * math.cos(k), math.sin(t) * math.cos(k), -math.sin(k))
    pos = (SHOULDER_X_MM + r * math.cos(t), r * math.sin(t), z)
    # yaw is measured from world X projected onto the plane normal to the approach
    dot = a[0]
    e0 = [1 - dot * a[0], -dot * a[1], -dot * a[2]]
    n = math.sqrt(sum(v * v for v in e0)); e0 = [v / n for v in e0]
    d = [a[2] * a[0], a[2] * a[1], -1 + a[2] * a[2]]
    n = math.sqrt(sum(v * v for v in d)); d = [v / n for v in d]
    cross = (e0[1] * d[2] - e0[2] * d[1], e0[2] * d[0] - e0[0] * d[2], e0[0] * d[1] - e0[1] * d[0])
    yaw = math.degrees(math.atan2(sum(a[i] * cross[i] for i in range(3)), sum(e0[i] * d[i] for i in range(3))))
    return pos, a, (-yaw) % 360  # station yaw runs the opposite way round the approach

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("r", type=float); p.add_argument("theta", type=float); p.add_argument("z", type=float)
    p.add_argument("--tilt", type=float, default=10); p.add_argument("--go", action="store_true")
    p.add_argument("--speed", type=float, default=25)
    g = p.parse_args()
    pos, a, yaw = pose(g.r, g.theta, g.z, g.tilt)
    ps = ",".join(f"{v:.1f}" for v in pos); as_ = ",".join(f"{v:.4f}" for v in a)
    roll = preview(ps, as_, "250")["outcome"]["pose"]["joints_degrees"][4]
    yaw = (250 + (ROLL_FIXED_FINGER_DOWN - roll)) % 360
    d = preview(ps, as_, f"{yaw:.1f}")
    o = d.get("outcome", {}); pp = o.get("pose", {})
    cx = axes(pp["quaternion"])[0] if "quaternion" in pp else None
    print(f"target {ps} yaw {yaw:.1f} | preview perr={pp.get('position_error_mm')} oerr={pp.get('orientation_error_degrees')} "
          f"closeX={[round(v, 2) for v in cx] if cx else None} {o.get('reason', d.get('error', ''))[:140]}")
    # safety: refuse to move unless the preview is close and the jaws really close downward
    t_, k_ = math.radians(g.theta), math.radians(g.tilt)
    want = (-math.sin(k_) * math.cos(t_), -math.sin(k_) * math.sin(t_), -math.cos(k_))  # 'down' within the arm's vertical plane
    ok = cx is not None and sum(cx[i] * want[i] for i in range(3)) > 0.97 and (pp.get("position_error_mm") or 0) < 4 and (pp.get("orientation_error_degrees") or 0) < 3
    if g.go and not ok:
        raise SystemExit("REFUSED: preview not clean, not moving")
    if g.go:
        out = subprocess.run([R, "move-pose", "arm", "--position-mm", ps, "--approach", as_, "--jaw-yaw-degrees",
                              f"{yaw:.1f}", "--speed-degrees-per-second", str(g.speed)], capture_output=True, text=True)
        try:
            m = json.loads(out.stdout); ac = m.get("achieved", {})
            print("MOVED", m.get("goal_status"), m["completion"]["outcome"], "pos", ac.get("position_mm"), "joints", ac.get("joints_degrees"))
        except Exception:
            print("MOVE FAILED", out.stdout[:300], out.stderr[:400]); raise SystemExit(1)
