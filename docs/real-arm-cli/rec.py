"""rec.py NAME: record the arm's current joints and tool pose under NAME in taught.json."""
import json, subprocess, sys, pathlib
S = pathlib.Path(__file__).parent
a = json.loads(subprocess.run([str(S / "r"), "state"], capture_output=True, text=True, check=True).stdout)["arms"][0]
f = S / "taught.json"
d = json.loads(f.read_text()) if f.exists() else {}
d[sys.argv[1]] = {"joints_degrees": a["measured_joints_degrees"], "position_mm": a["tool"]["position_mm"],
                  "approach": a["tool"]["orientation"]["approach"], "gripper_opening": a["gripper_opening"]}
f.write_text(json.dumps(d, indent=1))
print(sys.argv[1], d[sys.argv[1]])
