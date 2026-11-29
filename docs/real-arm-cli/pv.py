"""Preview a pose (no motion) and print reachability plus tool axes in world.
usage: pv.py X,Y,Z AX,AY,AZ YAW [YAW...]"""
import json, subprocess, sys
R = "/Users/shaunliew/.cache/uv/archive-v0/5on6gunxd4ryIP_8/bin/hebbian-rua"

def axes(q):
    x, y, z, w = q
    return (
        [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)],  # local X (closing)
        [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)],  # local Y
    )

def preview(pos, app, yaw):
    out = subprocess.run([R, "preview-pose", "arm", "--position-mm", pos, "--approach", app,
                          "--jaw-yaw-degrees", str(yaw)], capture_output=True, text=True)
    if out.returncode != 0 and not out.stdout:
        return {"error": out.stderr.strip()[:300]}
    return json.loads(out.stdout)

if __name__ == "__main__":
    pos, app, yaws = sys.argv[1], sys.argv[2], sys.argv[3:]
    for yaw in yaws:
        d = preview(pos, app, yaw)
        if "error" in d:
            print(yaw, d["error"]); continue
        o = d["outcome"]; p = o.get("pose", {})
        ax = axes(p["quaternion"]) if "quaternion" in p else None
        print(f"yaw={yaw} kind={o['kind']} ok={o.get('within_tolerance')} pos={p.get('position_mm')} "
              f"perr={p.get('position_error_mm')} oerr={p.get('orientation_error_degrees')} "
              f"joints={p.get('joints_degrees')}")
        if ax:
            print("   closeX=", [round(v, 2) for v in ax[0]], "localY=", [round(v, 2) for v in ax[1]],
                  "| ", o.get("reason", "")[:160])
