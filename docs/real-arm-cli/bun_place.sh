#!/bin/sh
# Carry the held piece to the plate X and release. Args: R (default 235) THETA (default 11)
S=/private/tmp/claude-501/-Users-shaunliew-Projects-rua/edfb4f69-189a-4cfe-870b-a805db76eabc/scratchpad
cd $S || exit 1
R=${1:-235}; TH=${2:-11}
go() { python3 polar.py "$@" --go | tail -1 || exit 1; }
go 252 36 124 --tilt 12 --speed 5
go 245 $TH 124 --tilt 12 --speed 5
go 240 $TH 80 --tilt 12 --speed 4
go $R $TH 56 --tilt 20 --speed 3
go $R $TH 38 --tilt 25 --speed 3
./r state | python3 -c "import json,sys; print('before release opening', json.load(sys.stdin)['arms'][0]['gripper_opening'])"
./r gripper arm 1 >/dev/null
go 225 $TH 72 --tilt 25 --speed 4
go 212 $TH 115 --tilt 30 --speed 6
