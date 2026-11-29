#!/bin/sh
# Bottom-bun pick, single grip (no pinch-and-drag). Arg: R grip depth (default 258).
S=/private/tmp/claude-501/-Users-shaunliew-Projects-rua/edfb4f69-189a-4cfe-870b-a805db76eabc/scratchpad
cd $S || exit 1
TH=55; R=${1:-258}
go() { python3 polar.py "$@" --go | tail -1 || exit 1; }
opening() { ./r state | python3 -c "import json,sys; print(json.load(sys.stdin)['arms'][0]['gripper_opening'])"; }
./r gripper arm 1 >/dev/null
go 215 $TH 112 --tilt 30 --speed 8
go 200 $TH 78 --tilt 30 --speed 6
go 222 $TH 64 --tilt 26 --speed 4
go 240 $TH 65 --tilt 12 --speed 4
go $R $TH 67 --tilt 12 --speed 3
go $R $TH 76 --tilt 12 --speed 3
./r gripper arm 0 >/dev/null; O=$(opening); echo "grip opening $O"
python3 -c "import sys; o=float('$O'); sys.exit(0 if 0.05 < o < 0.16 else 1)" || { echo "BAD GRIP (expected ~0.09) - stopping"; exit 1; }
go $R $TH 96 --tilt 12 --speed 2
go 255 $TH 122 --tilt 12 --speed 3
echo "lifted, opening $(opening)"
