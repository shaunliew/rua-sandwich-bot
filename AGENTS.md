# Agent guide

Hackathon project: phone sandwich orders built by one SO-101 arm.

**First-time setup or "run the sim":** follow `docs/SETUP.md` step by step, running each
step's Check. No arm is needed; scripted mode needs no keys.

- `sandwich/`: Python (black + ruff, line length 100). Uses the `hebbian-rua` SDK from the
  sibling checkout `../rua` (path dependency). The station and MuJoCo simulator also run
  from there (Hebbian's repo, reference only: never commit there).
- Two agents may work here at once, each in its own folder. Stage only your own paths
  (`git add sandwich/`), never `git add -A`.
- Never commit `.env` or keys. Ask Shaun before pushing.
- Robot safety: preview a pose before moving; a "completed" move does not prove a grasp,
  so check `was_limited` and a fresh camera image.
- Robotics skills (Antigravity plugin) are linked locally under `.claude/skills` and
  `.agents/skills` (git-ignored).
