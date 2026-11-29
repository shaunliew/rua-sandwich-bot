#!/bin/sh
# Bottom-bun pick recipe (cups taped in pencil circles). Stops at the first failed move.
S=/private/tmp/claude-501/-Users-shaunliew-Projects-rua/edfb4f69-189a-4cfe-870b-a805db76eabc/scratchpad
cd $S || exit 1
TH=55
go() { python3 polar.py "$@" --go | tail -1 || exit 1; }
opening() { ./r state | python3 -c "import json,sys; print(json.load(sys.stdin)['arms'][0]['gripper_opening'])"; }
./r gripper arm 1 >/dev/null
go 215 $TH 112 --tilt 30 --speed 6
go 200 $TH 78 --tilt 30 --speed 5
go 222 $TH 64 --tilt 26 --speed 3
go 240 $TH 65 --tilt 12 --speed 3
# light rim pinch, drag toward robot, release
go 254 $TH 66 --tilt 12 --speed 3
go 254 $TH 75 --tilt 12 --speed 3
./r gripper arm 0 >/dev/null; echo "pinch opening $(opening)"
go 240 $TH 82 --tilt 12 --speed 2
./r gripper arm 1 >/dev/null
# deeper grip on the middle
go 240 $TH 68 --tilt 12 --speed 3
go 262 $TH 67 --tilt 12 --speed 3
go 262 $TH 76 --tilt 12 --speed 3
./r gripper arm 0 >/dev/null; O=$(opening); echo "grip opening $O"
python3 -c "import sys; o=float('$O'); sys.exit(0 if 0.05 < o < 0.16 else 1)" || { echo "BAD GRIP (expected ~0.09) - stopping"; exit 1; }
go 262 $TH 96 --tilt 12 --speed 2
go 255 $TH 122 --tilt 12 --speed 3
echo "lifted, opening $(opening)"
