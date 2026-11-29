# What worked (bottom bun, cups taped in pencil circles, 2026-11-29)
Pose helper: polar.py R THETA Z --tilt T  (side grip, jaws close vertically, fixed finger below)
1. polar 200 55 78 --tilt 30      # stand-off beside bun
2. polar 222 55 64 --tilt 26      # lower, start sliding in
3. polar 240 55 65 --tilt 12      # flat, finger at bun edge (below bun underside)
4. polar 252 55 66 -> z 74, close # weak rim pinch
5. polar 232 55 76 (drag ~2cm toward robot), open
6. repeat 4-5 once more (254), then polar 262 55 67 -> z 76, close  => jaw tip on the X, opening ~0.095
7. polar 262 55 96, then 255 55 122 (lift)
Commanded z sags 5-11 mm at long reach; closed-on-bun opening ~0.09, on cup rim ~0.24, empty 0.012-0.087.

## Run 2 (scripted, worked first time)
- bun_pick.sh: theta 55, one pinch-and-drag, then deep grip at r=262; grip opening 0.087.
- bun_place.sh 235 11: release at tilt 25, tool z ~31 mm; bun landed flat on the plate X.
- Scripts hardcode the session scratchpad path in S=...; change it before reuse.

## Full-stack run (hand-taught spots in taught.json, replayed by burger.py)
Release poses that worked (burger.py place Z TILT R, theta 11):
- bottom bun: place 34 45 220
- patty (+tomato): place 50 45 243
- lettuce: hold at r=195, z=65, tilt 45 (steered by eye), open, pull finger back along its line
Grabs: bottom bun = taught as-is; patty = flat deep override (336, 65, tilt 12); lettuce = override (338, 64, tilt 12) with theta -3 deg.
Gripper force is at the station cap; thin pieces need more finger under them, not more squeeze.

## 2026-11-29: three layers stacked by the arm (bun, patty+tomato, lettuce); top bun picked but its release FAILED
- top bun grab (steered by eye): r=285, theta=-40.3, z=65, tilt 12 (burger.py override 285/65/12 with theta offset -2.5); slide in at z=59 then lift to 65 and close.
- top bun release at r=185, theta=11, z=60, tilt 45 slid the bun off the plate (too steep/fast); a teammate put it on by hand. Needs a flatter, lower, slower release.
- lettuce release (steered): r=195, theta=11, z=65, tilt 45.
- Grip-opening reading does not tell "holding" from "empty" reliably (both ~0.05-0.14); only a cup rim (>0.2) stands out. Confirm with a photo.
- Not yet done: one unattended run of all four pieces. burger.py place still needs the steered lettuce/top bun release poses wired in as defaults.
- top bun release try 2: r=175, theta=11, z~55, tilt 36, opened in 8 small steps: bun slid forward off the finger, across the stack, onto the far rim of the plate. The dome bun slides on the finger at 36 and 45 degrees as soon as the jaw opens; step-opening does not help. The finger could not be pulled back along its line from r=175 (out of reach).
- next idea: release at ~20 degrees (bun does not slide), about 2 cm short of the stack centre with its front on the stack, then close the gripper and nudge the bun forward to centre.
- top bun release try 5 (flat): r=238, theta=11, z~64, tilt 15, jaw opened fully. The finger was too low and pushed the lettuce sideways; the bun came off the finger to the side and ended up leaning beside the stack on the plate. Flat release needs the finger ~1 cm higher than this, and the bun still has to get off the finger somehow.
- Top bun release remains unsolved after 5 tries. Picks for all four pieces work from saved spots.
